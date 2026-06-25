"""Off-platform GnuCOBOL runner for stateless CBSA programs.

This is a *real* runner: it preprocesses a base COBOL program, compiles it with
GnuCOBOL (``cobc``), invokes it through a generated COBOL caller that drives the
COMMAREA, and reads the resulting field values back. It proves the off-platform
path described in ``RUNNER_DECISION.md`` for the programs that need no CICS file
control, no Db2, and no channels -- today: ``GETCOMPY`` and ``GETSCODE``.

Scope / how it decides support (``supports``):

* The only EXEC CICS verb it knows how to neutralize is ``RETURN`` (a no-op for
  a LINKed program -- control simply returns to the caller). Any other EXEC CICS
  verb (file control, LINK, channel/container, ABEND, ASKTIME, DELAY, named
  counters, ...) or any EXEC SQL means the program needs the stub layer that the
  z/OS zUnit runner / a fuller GnuCOBOL stub set provides, so ``supports`` returns
  ``False`` and the case is SKIPPED upstream (never silently "passed").

The preprocessing it performs:

* drop the leading ``CBL``/``PROCESS`` compiler-directive line(s);
* replace ``EXEC CICS RETURN ... END-EXEC`` with ``CONTINUE``.

Field I/O is driven by a small fixed-format copybook parser that enumerates the
elementary (USAGE DISPLAY) items of the COMMAREA copybook. Inputs from the
fixture's ``commarea_in`` are MOVEd in; every elementary field is DISPLAYed back
with a sentinel and parsed into ``commarea_out`` preserving PIC width (trailing
spaces / leading zeros are significant and retained).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

SUPPORTED_CICS_VERBS = {"RETURN"}

_EXEC_RE = re.compile(r"EXEC\s+(CICS|SQL)\b(.*?)\bEND-EXEC", re.IGNORECASE | re.DOTALL)
_CICS_VERB_RE = re.compile(r"EXEC\s+CICS\s+([A-Z0-9]+)", re.IGNORECASE)
_DIRECTIVE_RE = re.compile(r"^\s*(CBL|PROCESS)\b", re.IGNORECASE)
_SENTINEL = "@@CBSAFLD@@"


class UnsupportedProgram(Exception):
    pass


@dataclass
class Field:
    name: str
    pic: str
    numeric: bool
    length: int


def _src_path(repo_root: str, program: str) -> str:
    return os.path.join(repo_root, "src", "base", "cobol_src", f"{program}.cbl")


def _copy_dir(repo_root: str) -> str:
    return os.path.join(repo_root, "src", "base", "cobol_copy")


def _read_lines(path: str) -> List[str]:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read().splitlines()


def _commarea_copybook(repo_root: str, program: str) -> Optional[str]:
    """Find the copybook COPYed under ``01 DFHCOMMAREA`` in the program source."""
    lines = _read_lines(_src_path(repo_root, program))
    in_commarea = False
    for raw in lines:
        code = raw[6:72] if len(raw) > 6 else raw
        if len(raw) > 6 and raw[6] == "*":
            continue
        upper = code.upper()
        if re.search(r"\b01\s+DFHCOMMAREA\b", upper):
            in_commarea = True
            continue
        if in_commarea:
            m = re.search(r"\bCOPY\s+([A-Z0-9]+)", upper)
            if m:
                return m.group(1)
            # A new 01 / division ends the commarea group.
            if re.search(r"\b01\s+\w", upper) or "DIVISION" in upper:
                break
    return None


def _expand_pic(pic: str) -> tuple[bool, int]:
    """Return (is_numeric, byte_length) for a simple USAGE DISPLAY PIC string.

    Handles the forms used by the CBSA COMMAREA copybooks: X / 9 with optional
    ``(n)`` repeats, repeated symbols (e.g. ``XXXXXX``), and a trailing ``V99``
    style implied decimal (which adds no bytes). Signs/COMP are out of scope and
    raise UnsupportedProgram so we never silently mis-size a field.
    """
    p = pic.upper().strip().rstrip(".")
    if any(c in p for c in ("S", "COMP", "P", "B", "Z", "$", ",", "/")):
        raise UnsupportedProgram(f"unsupported PIC clause for off-platform run: {pic}")
    length = 0
    numeric = False
    i = 0
    while i < len(p):
        ch = p[i]
        if ch == "V":  # implied decimal point: no byte
            i += 1
            continue
        if ch in ("X", "9", "A"):
            if ch in ("9",):
                numeric = True
            count = 1
            j = i + 1
            if j < len(p) and p[j] == "(":
                k = p.find(")", j)
                count = int(p[j + 1 : k])
                i = k + 1
            else:
                i += 1
            length += count
        else:
            raise UnsupportedProgram(f"unsupported PIC symbol {ch!r} in {pic}")
    return numeric, length


def _parse_copybook_fields(repo_root: str, copybook: str) -> List[Field]:
    """Enumerate elementary (PIC-bearing) fields of a COMMAREA copybook.

    Concatenates continuation across lines until a terminating period, and keeps
    only items that carry a PIC clause (the elementary, comparable fields).
    """
    path = os.path.join(_copy_dir(repo_root), f"{copybook}.cpy")
    fields: List[Field] = []
    stmt = ""
    for raw in _read_lines(path):
        if len(raw) > 6 and raw[6] == "*":
            continue
        code = raw[6:72] if len(raw) > 6 else raw
        if not code.strip():
            continue
        stmt += " " + code.strip()
        if stmt.rstrip().endswith("."):
            _consume_data_stmt(stmt, fields)
            stmt = ""
    if stmt.strip():
        _consume_data_stmt(stmt, fields)
    return fields


def _consume_data_stmt(stmt: str, fields: List[Field]) -> None:
    s = stmt.strip().rstrip(".")
    m = re.match(r"(\d\d)\s+([A-Za-z0-9][A-Za-z0-9-]*)\s*(.*)$", s)
    if not m:
        return
    name, rest = m.group(2), m.group(3)
    pm = re.search(r"\bPIC(?:TURE)?\s+(?:IS\s+)?(\S+)", rest, re.IGNORECASE)
    if not pm:
        return  # group item -- not an elementary comparable field
    numeric, length = _expand_pic(pm.group(1))
    fields.append(Field(name=name, pic=pm.group(1), numeric=numeric, length=length))


def _preprocess(repo_root: str, program: str) -> str:
    """Return preprocessed fixed-format source text ready for GnuCOBOL."""
    lines = _read_lines(_src_path(repo_root, program))
    out: List[str] = []
    for raw in lines:
        if _DIRECTIVE_RE.match(raw) and "DIVISION" not in raw.upper():
            continue
        out.append(raw)
    text = "\n".join(out)

    def _replace(m: "re.Match[str]") -> str:
        kind = m.group(1).upper()
        body = m.group(2)
        if kind == "SQL":
            raise UnsupportedProgram("EXEC SQL present")
        verb_m = re.match(r"\s*([A-Z0-9]+)", body, re.IGNORECASE)
        verb = verb_m.group(1).upper() if verb_m else ""
        if verb not in SUPPORTED_CICS_VERBS:
            raise UnsupportedProgram(f"EXEC CICS {verb} not stubbed off-platform")
        # RETURN from a LINKed program is a no-op for our purposes.
        return "CONTINUE"

    return _EXEC_RE.sub(_replace, text)


class GnuCobolRunner:
    name = "gnucobol-offplatform"

    def __init__(self) -> None:
        self._cobc = shutil.which("cobc")

    # ---- support detection -------------------------------------------------
    def supports(self, program: str, repo_root: str) -> bool:
        if not self._cobc:
            return False
        src = _src_path(repo_root, program)
        if not os.path.isfile(src):
            return False
        text = "\n".join(_read_lines(src))
        if re.search(r"EXEC\s+SQL", text, re.IGNORECASE):
            return False
        for vm in _CICS_VERB_RE.finditer(text):
            if vm.group(1).upper() not in SUPPORTED_CICS_VERBS:
                return False
        return _commarea_copybook(repo_root, program) is not None

    # ---- execution ---------------------------------------------------------
    def invoke(
        self,
        program: str,
        fixture: Dict[str, Any],
        inj: Dict[str, Any],
        repo_root: str,
    ) -> Dict[str, Any]:
        if not self._cobc:
            raise UnsupportedProgram("cobc (GnuCOBOL) not installed")
        copybook = _commarea_copybook(repo_root, program)
        if not copybook:
            raise UnsupportedProgram("could not locate COMMAREA copybook")
        fields = _parse_copybook_fields(repo_root, copybook)
        commarea_in = fixture.get("commarea_in") or {}

        with tempfile.TemporaryDirectory(prefix=f"cbsa_{program}_") as work:
            module_so = self._compile_module(repo_root, program, work)
            caller = self._gen_caller(program, copybook, fields, commarea_in)
            caller_src = os.path.join(work, "cbsa_caller.cob")
            with open(caller_src, "w", encoding="utf-8") as fh:
                fh.write(caller)
            caller_bin = os.path.join(work, "cbsa_caller")
            self._run_cobc(
                ["-x", "-I", _copy_dir(repo_root), caller_src, "-o", caller_bin]
            )
            env = dict(os.environ)
            env["COB_LIBRARY_PATH"] = work + os.pathsep + env.get("COB_LIBRARY_PATH", "")
            proc = subprocess.run(
                [caller_bin], capture_output=True, text=True, env=env, timeout=60
            )
            if proc.returncode != 0:
                raise RuntimeError(
                    f"{program} caller exited {proc.returncode}:\n{proc.stderr}"
                )
            commarea_out = self._parse_output(proc.stdout, fields)

        # Supported programs touch no datastore: echo the seed unchanged so any
        # (absence of) mutation is visible in the golden.
        datastore_after = dict(fixture.get("datastore_seed") or {})
        _ = module_so  # kept compiled within the temp dir lifetime above
        return {"commarea_out": commarea_out, "datastore_after": datastore_after}

    # ---- helpers -----------------------------------------------------------
    def _run_cobc(self, args: List[str]) -> None:
        proc = subprocess.run(
            [self._cobc, *args], capture_output=True, text=True, timeout=120
        )
        if proc.returncode != 0:
            raise RuntimeError("cobc failed:\n" + proc.stdout + proc.stderr)

    def _compile_module(self, repo_root: str, program: str, work: str) -> str:
        text = _preprocess(repo_root, program)
        src = os.path.join(work, f"prog_{program.lower()}.cob")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(text)
        # Output the module named after the PROGRAM-ID so CALL '<PROGRAM>' resolves.
        so = os.path.join(work, f"{program}.so")
        self._run_cobc(["-m", "-I", _copy_dir(repo_root), src, "-o", so])
        return so

    def _gen_caller(
        self,
        program: str,
        copybook: str,
        fields: List[Field],
        commarea_in: Dict[str, Any],
    ) -> str:
        lines = [
            "       IDENTIFICATION DIVISION.",
            "       PROGRAM-ID. CBSACALL.",
            "       DATA DIVISION.",
            "       WORKING-STORAGE SECTION.",
            "       01 WS-COMMAREA.",
            f"      /     (commarea copybook {copybook})",
            f"           COPY {copybook}.",
            "       PROCEDURE DIVISION.",
            "       MAIN-PARA.",
        ]
        # Initialize, then apply inputs.
        lines.append("           INITIALIZE WS-COMMAREA")
        for raw_name, value in commarea_in.items():
            name = raw_name.strip()
            fld = next((f for f in fields if f.name.upper() == name.upper()), None)
            if fld is None:
                continue
            if fld.numeric:
                num = str(value).strip() or "0"
                lines.append(f"           MOVE {num} TO {fld.name}")
            else:
                lines.extend(self._emit_char_move(fld, str(value)))
        lines.append(f"           CALL '{program}' USING WS-COMMAREA")
        for fld in fields:
            lines.extend(self._emit_field_display(fld))
        lines.append("           GOBACK.")
        return "\n".join(lines) + "\n"

    # Fixed-format COBOL restricts code to columns 8-72; long character literals
    # (e.g. a 40-byte COMMAREA field) would overflow and silently truncate the
    # statement. Emit blanks as MOVE SPACES and split other values into small
    # reference-modified chunks so every generated line stays within column 72.
    _CHUNK = 12

    def _emit_char_move(self, fld: "Field", value: str) -> List[str]:
        if value == "" or value.strip(" ") == "":
            return [f"           MOVE SPACES TO {fld.name}"]
        out: List[str] = []
        pos = 0
        offset = 1
        while pos < len(value) and offset <= fld.length:
            chunk = value[pos : pos + self._CHUNK]
            take = min(len(chunk), fld.length - offset + 1)
            chunk = chunk[:take]
            lit = chunk.replace('"', '""')
            out.append(
                f'           MOVE "{lit}" TO {fld.name}({offset}:{take})'
            )
            pos += take
            offset += take
        return out

    def _emit_field_display(self, fld: "Field") -> List[str]:
        # Three short statements (NO ADVANCING) produce a single output line the
        # parser matches, keeping each generated line well within column 72.
        return [
            f'           DISPLAY "{_SENTINEL}{fld.name}=[<"',
            "               WITH NO ADVANCING",
            f"           DISPLAY {fld.name} WITH NO ADVANCING",
            '           DISPLAY ">]"',
        ]

    def _parse_output(self, stdout: str, fields: List[Field]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        pat = re.compile(
            re.escape(_SENTINEL) + r"([A-Za-z0-9-]+)=\[<(.*?)>\]", re.DOTALL
        )
        for m in pat.finditer(stdout):
            out[m.group(1)] = m.group(2)
        return out

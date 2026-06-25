"""Suite discovery: find fixtures, pair them with golden masters.

Layout (conventions sec.1), relative to a *suite root* (default: the repo's
``test/`` directory):

    <root>/<PROGRAM>/fixtures/<PROGRAM>__<case>.json     # input fixture
    <root>/golden/<PROGRAM>/<PROGRAM>__<case>.golden.json # recorded output

The harness self-test reuses the exact same layout under
``test/harness/selftest`` so the engine is exercised without touching the
per-program directories owned by the other child sessions.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

# <PROGRAM>__<case>.json  (PROGRAM upper-case, case lower_snake_case)
_FIXTURE_RE = re.compile(r"^(?P<program>[A-Z0-9]+)__(?P<case>[a-z0-9_]+)\.json$")


@dataclass
class Case:
    """One characterization case: a fixture and its expected golden."""

    program: str
    case: str
    fixture_path: str
    golden_path: str

    @property
    def name(self) -> str:
        return f"{self.program}__{self.case}"

    def load_fixture(self) -> Dict[str, Any]:
        with open(self.fixture_path, "r", encoding="utf-8") as fh:
            return json.load(fh)

    def has_golden(self) -> bool:
        return os.path.isfile(self.golden_path)

    def load_golden(self) -> Dict[str, Any]:
        with open(self.golden_path, "r", encoding="utf-8") as fh:
            return json.load(fh)


def default_suite_root(repo_root: str) -> str:
    return os.path.join(repo_root, "test")


def golden_path_for(suite_root: str, program: str, case: str) -> str:
    return os.path.join(
        suite_root, "golden", program, f"{program}__{case}.golden.json"
    )


def discover(suite_root: str, only_program: Optional[str] = None) -> List[Case]:
    """Discover every fixture under ``suite_root`` and pair it with its golden.

    ``only_program`` optionally restricts discovery to a single program id.
    Cases are returned sorted by (program, case) for stable ordering.
    """
    cases: List[Case] = []
    for entry in sorted(os.listdir(suite_root)):
        program_dir = os.path.join(suite_root, entry)
        fixtures_dir = os.path.join(program_dir, "fixtures")
        if entry == "golden" or not os.path.isdir(fixtures_dir):
            continue
        if only_program and entry != only_program:
            continue
        for fname in sorted(os.listdir(fixtures_dir)):
            m = _FIXTURE_RE.match(fname)
            if not m:
                # Ignore .gitkeep and any non-conforming files.
                continue
            program = m.group("program")
            case = m.group("case")
            if program != entry:
                # Filename program must match its directory (conventions sec.1).
                raise ValueError(
                    f"fixture {fname} lives in {entry}/ but names program {program}"
                )
            cases.append(
                Case(
                    program=program,
                    case=case,
                    fixture_path=os.path.join(fixtures_dir, fname),
                    golden_path=golden_path_for(suite_root, program, case),
                )
            )
    return sorted(cases, key=lambda c: (c.program, c.case))

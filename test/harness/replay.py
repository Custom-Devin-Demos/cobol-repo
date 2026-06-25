#!/usr/bin/env python3
"""CBSA characterization-test replay/diff harness (conventions sec.7).

Two modes:

  replay   For every fixture, set up the injected world, invoke the program
           through the runner seam, capture actual commarea_out + datastore_after,
           normalize, and DIFF against the committed golden. Exit non-zero on any
           diff (fails the build). Programs with no off-platform runner are SKIPPED
           (reported, not failed) -- they are ready for the z/OS zUnit runner.

  record   Explicit, opt-in. Regenerate golden masters for the (runnable) cases.
           Regenerating is a deliberate, reviewed act: the diff in the golden
           files is the audit trail (conventions sec.5/7).

Usage:
  python3 test/harness/replay.py replay
  python3 test/harness/replay.py replay --program GETCOMPY
  python3 test/harness/replay.py replay --suite test/harness/selftest
  python3 test/harness/replay.py record --program GETSCODE [--suite ...]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import normalize, runner, suite  # noqa: E402

PASS, FAIL, SKIP, ERROR, MISSING = "PASS", "FAIL", "SKIP", "ERROR", "MISSING-GOLDEN"

# Required-honesty preamble for off-platform-recorded goldens (shared context).
DERIVED_NOTE = (
    "Derived from static source analysis / off-platform GnuCOBOL run; "
    "to be confirmed against a live CICS/Db2/VSAM region by the harness."
)


def repo_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _result_line(status: str, case: suite.Case, detail: str = "") -> str:
    tail = f"  {detail}" if detail else ""
    return f"[{status:<13}] {case.name}{tail}"


def run_replay(suite_root: str, only: Optional[str], strict_skips: bool) -> int:
    root = repo_root()
    reg = runner.default_registry(root)
    cases = suite.discover(suite_root, only)
    if not cases:
        print(f"No fixtures discovered under {suite_root} (nothing to replay).")
        return 0

    counts = {PASS: 0, FAIL: 0, SKIP: 0, ERROR: 0, MISSING: 0}
    failures: List[str] = []

    for case in cases:
        fixture = case.load_fixture()
        try:
            result = runner.invoke_program(reg, case.program, fixture, root)
        except Exception as exc:  # runner claimed support but blew up
            counts[ERROR] += 1
            failures.append(case.name)
            print(_result_line(ERROR, case, str(exc).splitlines()[0]))
            continue

        if result.status == "unsupported":
            counts[SKIP] += 1
            print(_result_line(SKIP, case, result.reason or ""))
            continue

        if not case.has_golden():
            counts[MISSING] += 1
            failures.append(case.name)
            print(
                _result_line(
                    MISSING, case, f"no golden at {os.path.relpath(case.golden_path, root)}"
                )
            )
            continue

        golden = case.load_golden()
        diff_lines = normalize.diff(golden, result.as_golden_body())
        if diff_lines:
            counts[FAIL] += 1
            failures.append(case.name)
            print(_result_line(FAIL, case, f"via {result.runner}"))
            for line in diff_lines:
                print(line)
        else:
            counts[PASS] += 1
            print(_result_line(PASS, case, f"via {result.runner}"))

    print(
        "\n"
        f"replay summary: {counts[PASS]} passed, {counts[FAIL]} failed, "
        f"{counts[SKIP]} skipped (no off-platform runner), "
        f"{counts[MISSING]} missing-golden, {counts[ERROR]} errored."
    )
    if failures:
        print("FAILED: " + ", ".join(sorted(failures)))
    if strict_skips and counts[SKIP]:
        print("--strict-skips: treating skipped cases as failures.")
        return 1
    return 1 if (counts[FAIL] or counts[ERROR] or counts[MISSING]) else 0


def run_record(suite_root: str, only: Optional[str]) -> int:
    root = repo_root()
    reg = runner.default_registry(root)
    cases = suite.discover(suite_root, only)
    if not cases:
        print(f"No fixtures discovered under {suite_root} (nothing to record).")
        return 0

    wrote = skipped = errored = 0
    for case in cases:
        fixture = case.load_fixture()
        try:
            result = runner.invoke_program(reg, case.program, fixture, root)
        except Exception as exc:
            errored += 1
            print(_result_line(ERROR, case, str(exc).splitlines()[0]))
            continue
        if result.status == "unsupported":
            skipped += 1
            print(_result_line(SKIP, case, "cannot record off-platform; needs z/OS runner"))
            continue

        body = result.as_golden_body()
        golden = {
            "program": case.program,
            "case": case.case,
            "commarea_out": body["commarea_out"],
            "datastore_after": body["datastore_after"],
            "notes": DERIVED_NOTE,
        }
        os.makedirs(os.path.dirname(case.golden_path), exist_ok=True)
        with open(case.golden_path, "w", encoding="utf-8") as fh:
            json.dump(golden, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        wrote += 1
        print(_result_line("RECORDED", case, os.path.relpath(case.golden_path, root)))

    print(f"\nrecord summary: {wrote} written, {skipped} skipped, {errored} errored.")
    return 1 if errored else 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["replay", "record"])
    parser.add_argument(
        "--suite",
        default=None,
        help="suite root (default: the repo's test/ directory)",
    )
    parser.add_argument("--program", default=None, help="restrict to one PROGRAM id")
    parser.add_argument(
        "--strict-skips",
        action="store_true",
        help="(replay) fail the build if any case is skipped for lack of a runner",
    )
    args = parser.parse_args(argv)

    suite_root = args.suite or suite.default_suite_root(repo_root())
    suite_root = os.path.abspath(suite_root)
    if not os.path.isdir(suite_root):
        print(f"suite root does not exist: {suite_root}", file=sys.stderr)
        return 2

    if args.mode == "replay":
        return run_replay(suite_root, args.program, args.strict_skips)
    return run_record(suite_root, args.program)


if __name__ == "__main__":
    raise SystemExit(main())

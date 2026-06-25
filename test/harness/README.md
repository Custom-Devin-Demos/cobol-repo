# CBSA Characterization-Test Harness

Shared replay/diff harness for the CBSA safety net. It replays every committed
input **fixture** through the program under test, captures the actual output, and
**diffs it against the committed golden master**, failing on any difference. This
is how a future migration (to Java, or a re-hosted COBOL runtime) is validated:
same inputs in, byte-identical `commarea_out` + `datastore_after` out.

Read `doc/SAFETY_NET_CONVENTIONS.md` (the contract) and `RUNNER_DECISION.md` (why
this harness is shaped the way it is) first. This README is the operator's guide.

## Layout

```
test/<PROGRAM>/fixtures/<PROGRAM>__<case>.json        # input fixtures (per-program children)
test/golden/<PROGRAM>/<PROGRAM>__<case>.golden.json   # recorded outputs
test/harness/replay.py                                # the CLI (replay / record)
test/harness/ci-replay.sh                             # CI entrypoint (called by build.sh)
test/harness/lib/                                     # the engine (suite/normalize/injection/runner)
test/harness/selftest/                                # the harness's own smoke tests
```

## Requirements

* **Python 3** (stdlib only — no pip installs). Required to run the harness.
* **GnuCOBOL** (`cobc`) — optional. Only needed to *execute* the programs the
  off-platform runner supports (today: `GETCOMPY`, `GETSCODE`). Install with
  `sudo apt-get install -y gnucobol`. Without it, those cases are skipped (not
  failed). The faithful runner for the rest is IBM zUnit on z/OS — see
  `RUNNER_DECISION.md`.

## Running the suite locally

```bash
# Replay every committed fixture against its golden (this is what CI runs):
python3 test/harness/replay.py replay

# Restrict to one program:
python3 test/harness/replay.py replay --program GETSCODE

# Replay the harness's own self-tests (proves the engine + GnuCOBOL path work):
python3 test/harness/replay.py replay --suite test/harness/selftest
```

Output is one line per case:

```
[PASS         ] GETCOMPY__happy_path  via gnucobol-offplatform
[FAIL         ] GETSCODE__happy_path  via gnucobol-offplatform
  ~ commarea_out.SORTCODE: expected '000000', actual '987654'
[SKIP         ] INQACC__smoke  no off-platform runner can execute this program yet ...
```

* **PASS** — actual matched the golden.
* **FAIL** — a behavioral diff; a readable per-field diff is printed. Exit code 1.
* **SKIP** — no available runner can execute this program off-platform yet (heavy
  `EXEC CICS`/`EXEC SQL`); it is ready for the z/OS zUnit runner. Skips do **not**
  fail the build unless you pass `--strict-skips`.
* **MISSING-GOLDEN** — a runnable fixture has no golden; this fails the build
  (every fixture must have exactly one golden — conventions §4/§5).

`replay` exits non-zero if there is any FAIL, MISSING-GOLDEN, or ERROR.

## `replay` vs `record`

* `replay` is read-only: it verifies and never writes goldens. Use it always,
  and it is what CI runs.
* `record` is the **explicit, opt-in** mode that (re)generates golden masters from
  the runner's actual output. **Regenerating a golden is a deliberate, reviewed
  act** — the diff in the committed golden files is the audit trail (conventions
  §7). Never hand-edit a golden to make a test pass.

```bash
# Regenerate the golden(s) for an INTENTIONAL behavior change, one program at a time:
python3 test/harness/replay.py record --program GETSCODE
git diff test/golden/GETSCODE/        # <- review this diff carefully before committing
```

`record` only writes goldens for cases a runner can actually execute; it skips the
rest (you cannot record what you cannot run — those goldens are produced by the
z/OS runner / careful static derivation per the shared context).

## Regenerating a golden for an intentional behavior change

1. Make the (intended) source change.
2. `python3 test/harness/replay.py record --program <PROGRAM>`.
3. `git diff test/golden/<PROGRAM>/` and confirm every changed field is expected.
4. Commit the golden change **with** the source change so a reviewer sees the
   behavior delta in one place. An unexplained golden change in a PR is a red flag.

## Adding a new program to the suite

Per-program design docs/fixtures/goldens are authored by the per-program child
sessions, not here. To wire a program in:

1. Add fixtures `test/<PROGRAM>/fixtures/<PROGRAM>__<case>.json` (conventions §4):
   one per branch in the design doc's branch map — happy path, every distinct
   fail-code / `COMM-SUCCESS='N'` branch, and boundary values.
2. Produce the matching golden `test/golden/<PROGRAM>/<PROGRAM>__<case>.golden.json`
   (conventions §5). Off-platform: `record` it if a runner supports the program;
   otherwise derive it by static source analysis (with the required honesty note)
   pending confirmation on a live region.
3. `python3 test/harness/replay.py replay --program <PROGRAM>` to confirm it pairs
   and diffs. No harness code change is needed — discovery is automatic.

If the program needs a runner that does not exist yet (CICS file control, Db2,
channels), it will report SKIP until the z/OS zUnit runner (or an extended stub
set) is registered in `lib/runner.py:default_registry`. The fixtures/goldens you
add are still valid and will start being enforced the moment a runner supports it.

## How it plugs into CI

`build.sh` runs `bash test/harness/ci-replay.sh` after the Maven build. That script
runs `replay` and fails the build on any diff. It is gated: no `python3` → warn and
pass; no fixtures yet → no-op; unsupported programs → skipped. See
`RUNNER_DECISION.md` for the full rationale.

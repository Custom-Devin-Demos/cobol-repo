# CBSA Characterization-Test Runner — Decision Record

Owner: Group H (cross-cutting harness). Scope: pick and justify the test-runner
technology for the safety net, then build the replay/diff engine and CI hook that
every per-program child session's fixtures/goldens plug into.

---

## TL;DR — Decision

**Primary target: (a) IBM zUnit on z/OS against the existing CICS/Db2/VSAM region.**
It is the only faithful way to execute the bulk of these programs, which lean
heavily on `EXEC CICS` (LINK, file control, channel/container, ABEND, named
counters, ASKTIME/FORMATTIME, DELAY) and `EXEC SQL` (Db2).

**Secondary, implemented now: (b) an off-platform GnuCOBOL runner** that actually
executes the *stateless* programs (`GETCOMPY`, `GETSCODE`) today, proving the
off-platform path is real, and giving us a runnable engine for the simplest tier
plus a fast local feedback loop. The runner is a pluggable seam
(`invoke_program(program, fixture)`), so the z/OS zUnit runner drops in behind the
same interface without touching any fixture, golden, or the diff engine.

The replay/diff engine itself is **runner-agnostic**: it loads a fixture, asks the
runner registry to produce `commarea_out` + `datastore_after`, normalizes, and
diffs against the committed golden. Programs with no available runner are
**skipped** (reported, never silently passed) until the z/OS runner is wired in.

---

## Investigation: can the base COBOL run off-platform?

Environment used: **GnuCOBOL `cobc` 3.1.2.0** (`apt install gnucobol`, candidate v5
metapackage → installs the 3.1.2 toolchain on this Ubuntu image). Java 17 + Maven
3.6.3 + Python 3.12 are also present.

### What works

A program whose only mainframe-isms are the `CBL` compiler directive and an
`EXEC CICS RETURN` compiles and **runs** off-platform once those two are handled:

* drop the leading `CBL CICS('SP,EDF')` directive line (GnuCOBOL rejects it:
  `invalid system-name 'CBL'`);
* treat `EXEC CICS RETURN ... END-EXEC` as a no-op (`CONTINUE`) — for a LINKed
  business program, RETURN just hands control back to the caller.

Result, executed locally through a generated COBOL caller driving the COMMAREA:

```
GETCOMPY  -> company-name = "CICS Bank Sample Application" (PIC X(40), space-padded)
GETSCODE  -> SORTCODE     = "987654"                       (PIC X(6))
```

Both are committed as harness self-tests (`test/harness/selftest/`) and pass
`replay`. This is genuine execution, not a trace.

### What breaks

GnuCOBOL 3.1.2 has **no built-in CICS or Db2 preprocessor**. Feeding it an
`EXEC CICS`/`EXEC SQL` verb other than the handled `RETURN` yields, e.g.:

```
error: unknown statement 'EXEC'
```

On z/OS these are expanded by the CICS translator and the Db2 coprocessor before
compile; off-platform there is nothing to expand them. The base programs use them
pervasively — verb inventory across `src/base/cobol_src/*.cbl`:

| EXEC CICS verb (count) | Why it blocks off-platform execution |
|---|---|
| `ASSIGN` 252 | reads EIB/system fields (EIBTASKN, APPLID, ABCODE…) — needs an EIB stub |
| `LINK` 140 | calls another program with a COMMAREA — needs in-process dispatch |
| `ABEND` 58 | task abend — needs trapping + ABCODE capture |
| `RETURN` 49 | **handled** (no-op for a LINKed program) |
| `SEND` 45 | 3270 BMS map output (presentation programs) |
| `ASKTIME` 34 / `FORMATTIME` 33 | clock — needs the fixed-clock injection |
| `DELAY` 17 | wall-clock wait — must become a no-op |
| `SYNCPOINT` 16 | unit-of-work commit — needs a txn stub |
| `READ/WRITE/REWRITE/DELETE/STARTBR/READPREV/ENDBR` ~22 | VSAM file control — needs a file-control stub backed by `datastore_seed` |
| `GET/PUT` (container) 12 | channel/container I/O (CRDTAGY*) — needs a container stub |
| `INQUIRE/SET/ENQ/DEQ/HANDLE/BIF/RUN` ~30 | misc system services / async |

`EXEC SQL` appears in 10 programs (BANKDATA, CREACC, CRECUST, DBCRFUN, DELACC,
DELCUS, INQACC, INQACCCU, UPDACC, XFRFUN) — every one of those needs a Db2 stub
backed by the fixture's seeded `ACCOUNT`/`CONTROL`/`PROCTRAN` tables.

So: only `GETCOMPY` and `GETSCODE` run off-platform **as-is**. Everything else
needs either a real CICS/Db2 region (option a) or a substantial stub layer
(option b extended).

---

## Options & tradeoffs

### (a) IBM zUnit on z/OS — **chosen primary**

Run the unmodified programs in the existing CICS TS 6.1 region with Db2 and VSAM,
driving each through its COMMAREA (or channel/container for CRDTAGY*) via zUnit.

* **Pros:** maximum fidelity — the actual CICS translator, Db2 coprocessor, VSAM
  access method, EBCDIC collation, packed/zoned arithmetic, named counters and
  abend behavior. This is the behavior we are characterizing; goldens captured
  here are authoritative.
* **Cons:** needs z/OS access + a controlled region; slower feedback; seeding
  `datastore_seed` means loading VSAM/Db2 state per case; not runnable in a plain
  PR CI container without a z/OS connection.

### (b) Off-platform GnuCOBOL + CICS/SQL stubs

Translate `EXEC CICS`/`EXEC SQL` into `CALL`s to stub modules backed by the
fixture's `datastore_seed` (in-memory tables/files), a fixed clock, a seeded RNG,
pre-seeded named counters, and stubbed credit-agency responses (conventions §3).

* **Pros:** runs in any CI container; fast; no mainframe needed; great inner loop.
* **Cons:** fidelity risk — the stubs, not CICS/Db2, define behavior, so a stub
  bug can bake a *wrong* behavior into a golden. EBCDIC vs ASCII collation, packed
  decimal, SQLCODE edge cases, abend semantics and async timing are easy to get
  subtly wrong. Building faithful stubs for file control + Db2 + channels + the
  EIB is a large effort.

### Why (a) primary, (b) as an implemented partial

We are recording *existing mainframe behavior*; (a) is the source of truth. But a
pure-z/OS loop is slow and unavailable in PR CI, so we implement (b) for the tier
that needs no stubs (proven runnable today) and keep the engine ready to grow the
stub set or defer to z/OS. The pluggable seam means the choice is not all-or-
nothing: each program is routed to the first runner that `supports()` it.

---

## Architecture (what Group H delivered)

```
test/harness/
  RUNNER_DECISION.md      <- this file
  README.md               <- how to run replay/record, add a program, regenerate goldens
  replay.py               <- CLI: `replay` (diff, fail on any diff) and `record` (opt-in)
  ci-replay.sh            <- CI entrypoint (called from build.sh); gated, fails on diff
  lib/
    suite.py              <- discover fixtures, pair with goldens (conventions §1)
    injection.py          <- standard fixed nondeterminism values (conventions §3)
    normalize.py          <- normalize golden shape + readable per-field diff (§4/§5)
    runner.py             <- invoke_program(program, fixture) seam + runner registry
    gnucobol_runner.py    <- off-platform GnuCOBOL runner for stateless programs
  selftest/               <- harness's own fixtures/goldens (disjoint from per-program dirs)
    GETCOMPY/ GETSCODE/ golden/
```

**The seam.** `runner.invoke_program(registry, program, fixture, repo_root)` resolves
injections, finds the first runner whose `supports(program)` is true, and returns
either `status="ran"` (with `commarea_out`/`datastore_after` to diff) or
`status="unsupported"` (→ skipped). A runner is anything implementing
`supports()` + `invoke()`. To add the z/OS zUnit runner: implement that interface
(it would `supports()` every program when run on-platform) and register it in
`runner.default_registry()` ahead of / alongside the GnuCOBOL runner. **No fixture,
golden, or engine code changes.**

**The GnuCOBOL runner.** For a supported program it: drops the `CBL` directive,
rewrites `EXEC CICS RETURN`→`CONTINUE`, compiles the program as a GnuCOBOL module
named after its PROGRAM-ID, generates a COBOL caller that `COPY`s the COMMAREA
copybook, MOVEs in `commarea_in`, `CALL`s the program, and `DISPLAY`s every
elementary field (PIC width preserved, so leading zeros / trailing spaces survive).
It `supports()` a program only if it has **no `EXEC SQL`** and **no `EXEC CICS`
verb other than `RETURN`** — otherwise it returns unsupported so nothing is ever
falsely "passed".

---

## Nondeterminism injection (shared with all programs)

The standard fixed values (conventions §3) live in one place, `lib/injection.py`
(fixed clock `2020-01-01T00:00:00Z`, abstime `0`, RANDOM seed `1`, EIBTASKN
`0000001`, DELAY no-op, credit score `500`/`COMM-SUCCESS='Y'`, APPLID `CICSTEST`).
Whichever runner executes a program consumes these so goldens are reproducible.
The stateless programs run today have no nondeterminism, but the seam already
threads the resolved injections into every `invoke()`.

---

## CI hook

`build.sh` calls `test/harness/ci-replay.sh` after `mvn clean package`. The script
runs `replay` over the committed suite and **fails the build on any diff**. It is
gated so it never breaks the existing Java/frontend build: if `python3` is absent
it warns and exits 0, and programs with no available runner are skipped (not
failed). When the suite has no fixtures yet (pre-integration) it is a no-op.

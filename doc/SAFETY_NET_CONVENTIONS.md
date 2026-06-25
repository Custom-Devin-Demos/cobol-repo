# CBSA Characterization-Test & Design-Doc Safety Net — Conventions

This document defines the **exact, mandatory format** that every contributor (human or
Devin child session) must follow when adding design docs, characterization tests, fixtures,
and golden masters to the CBSA base COBOL application (`src/base/cobol_src/`).

The goal of the safety net: **record the current observable behavior of every base COBOL
program** so that any future migration off the mainframe (e.g. to Java, or to a re-hosted
COBOL runtime) can be validated by replaying the same inputs and diffing against the
recorded ("golden") outputs. We are characterizing *existing* behavior, not asserting that
the behavior is *correct*. Do not "fix" behavior; record it as-is.

> Terminology: **COMMAREA** = the CICS communication area used to pass data into and out of a
> called program (its data contract). **Characterization test** = a test that captures actual
> current output for a given input and locks it in as the expected value (the "golden master").

---

## 1. Repository layout

```
doc/
  SAFETY_NET_CONVENTIONS.md        <- this file (the contract)
  CBSA_Program_Inventory.md        <- inventory + work-partition map + coverage matrix
  design/
    <PROGRAM>.md                   <- one design doc per program (e.g. INQACC.md)
test/
  <PROGRAM>/                       <- mirrors src/base/cobol_src/<PROGRAM>.cbl
    <PROGRAM>.driver.<ext>         <- characterization test driver for the program
    fixtures/
      <PROGRAM>__<case>.json       <- one input fixture per test case
  golden/
    <PROGRAM>/
      <PROGRAM>__<case>.golden.json  <- recorded output for the matching fixture
  harness/                         <- shared replay/diff harness (owned by the harness session)
    README.md                      <- how to run the suite + regenerate goldens
```

`<PROGRAM>` is the upper-case program id exactly as it appears in `src/base/cobol_src/`
(e.g. `INQACC`, `CRDTAGY1`, `BANKDATA`). `<case>` is a lower-snake-case identifier
describing the scenario (e.g. `happy_path`, `fail_code_1`, `account_not_found`,
`boundary_max_balance`).

Children operate on **disjoint** programs and therefore disjoint directories. The only
shared, conflict-prone files are `doc/CBSA_Program_Inventory.md` and any index docs; do not
edit those from a per-program child session — the orchestrator owns them.

---

## 2. Design-doc format (`doc/design/<PROGRAM>.md`)

Every design doc MUST contain these sections, in this order, with these exact H2 headings:

```markdown
# <PROGRAM>

## Purpose
One short paragraph: what business function this program performs.

## Role
One of: presentation (BMS) | business-logic | batch | credit-agency-stub | utility.

## Transaction ID
The CICS transaction id(s) that drive this program (from etc/install/base/installjcl/BANK.csd),
or "N/A — invoked via EXEC CICS LINK with COMMAREA" for called business-logic programs,
or "N/A — batch (JCL <jobname>)" for batch programs.

## COMMAREA contract
- Copybook: src/base/cobol_copy/<NAME>.cpy   (or "channel/container <CHANNEL>/<CONTAINER>" for CRDTAGY*)
- Inputs (fields the caller must set before invocation), with PIC clauses.
- Outputs (fields the program sets on return), with PIC clauses.
- Status/return fields (e.g. COMM-SUCCESS, COMM-FAIL-CODE) and their meaning.

## Datastores touched
Table of every VSAM file and Db2 table, with access mode:
| Datastore | Type | Access (R / W / U / D) | Notes |

## Branch / decision map
Enumerate every observable branch the characterization tests must cover: the happy path,
plus each distinct value of the fail/return code, plus boundary conditions. Give each branch a
stable id matching a fixture <case> name.

## Failure modes
How the program signals failure (fail codes, abends via ABNDPROC, EXEC CICS ABEND codes,
SQLCODE handling). List each and how a test reproduces it.

## Nondeterminism & injection strategy
List every source of nondeterminism (FUNCTION RANDOM, FUNCTION CURRENT-DATE, EXEC CICS ASKTIME/
FORMATTIME, EIBTASKN-seeded logic, EXEC CICS DELAY, async child tasks, named-counter ordering).
For each, state the exact injection used to make it deterministic (fixed clock value, fixed
RANDOM seed, pre-seeded named counter value, stubbed credit-agency response, removed/zeroed delay).
If a program has no nondeterminism, write "None.".
```

---

## 3. Nondeterminism injection — standard values

All tests MUST neutralize nondeterminism using these **shared fixed values** so goldens are
reproducible across machines:

| Source | Standard injection |
|---|---|
| Clock (`CURRENT-DATE`, `ASKTIME`, `FORMATTIME`) | Fixed instant `2020-01-01 00:00:00` (UTC), abstime `0`. |
| `FUNCTION RANDOM(seed)` / `EIBTASKN` seed | Fixed seed `1`; `EIBTASKN` = `0000001`. |
| `EXEC CICS DELAY` | Treated as no-op (zero wait) by the harness. |
| Credit-agency response (CRDTAGY1-5) | Stubbed fixed credit score `500`, `COMM-SUCCESS='Y'`. |
| Named counters (account no / customer no) | Pre-seeded so the next allocation is a fixed known value (document the exact value per program). |
| `APPLID` / region identifiers | Fixed literal `CICSTEST`. |

If a program needs a different value, document the override in its design doc and in the
fixture file. Never let a real wall-clock, real RNG, or real counter leak into a golden.

---

## 4. Fixture format (`test/<PROGRAM>/fixtures/<PROGRAM>__<case>.json`)

JSON, one object per case. The fixture fully describes the input world for one replay:

```json
{
  "program": "INQACC",
  "case": "happy_path",
  "description": "Reads an existing account by number and returns its details.",
  "commarea_in": {
    "//": "Field names match the COMMAREA copybook 01-level names (without the COMM- noise where unambiguous).",
    "INQACC-ACCNO": "0000000001",
    "INQACC-SCODE": "987654"
  },
  "injections": {
    "clock": "2020-01-01T00:00:00Z",
    "random_seed": 1,
    "eibtaskn": "0000001"
  },
  "datastore_seed": {
    "ACCOUNT": [
      { "ACCOUNT_SORTCODE": "987654", "ACCOUNT_NUMBER": "0000000001", "ACCOUNT_TYPE": "CURRENT", "ACCOUNT_AVAILABLE_BALANCE": "00001000.00" }
    ],
    "CUSTOMER": [],
    "PROCTRAN": [],
    "CONTROL": [],
    "ABNDFILE": []
  }
}
```

Rules:
- `commarea_in` keys are the copybook field names; values are strings sized to the PIC clause
  (zero/space padded as the field requires). Numeric fields are quoted strings to preserve
  leading zeros and avoid float rounding.
- `datastore_seed` declares the **starting state** of every datastore the program reads or
  writes. An empty array means "table/file exists but is empty". Only include datastores the
  program actually touches (per its inventory row).
- `injections` overrides the standard fixed values from §3 only when needed.

---

## 5. Golden-master format (`test/golden/<PROGRAM>/<PROGRAM>__<case>.golden.json`)

JSON, the recorded output for the matching fixture. Same `program`/`case` keys so the
harness can pair them by name. Captures BOTH the returned COMMAREA and the post-run datastore
state (so writes/inserts/deletes are characterized):

```json
{
  "program": "INQACC",
  "case": "happy_path",
  "commarea_out": {
    "INQACC-ACCNO": "0000000001",
    "INQACC-AVAIL-BAL": "00001000.00",
    "COMM-SUCCESS": "Y",
    "COMM-FAIL-CODE": " "
  },
  "datastore_after": {
    "ACCOUNT": [ { "...": "unchanged rows echoed so diffs are visible" } ],
    "PROCTRAN": []
  },
  "notes": "Read-only path; datastores unchanged from seed."
}
```

Rules:
- Field ordering is normalized by the harness before diffing, so authors need not sort.
- Goldens are **generated by the harness**, then committed. Never hand-edit a golden to make a
  test pass — regenerate it (see §7) and review the diff.
- A golden is the source of truth for "current behavior". A change to a golden in a future PR
  is a flag that observable behavior changed and must be reviewed deliberately.

---

## 6. Test driver (`test/<PROGRAM>/<PROGRAM>.driver.<ext>`)

The driver loads each fixture for its program, sets up the injected world (clock, seed,
counters, stubbed credit agency, seeded datastores), invokes the program through its COMMAREA
(or channel/container for CRDTAGY*), and emits the actual `commarea_out` + `datastore_after`
in the golden JSON shape. The concrete runner technology (IBM zUnit on z/OS vs an off-platform
GnuCOBOL/container harness with CICS/SQL stubs) is decided and documented by the harness
session under `test/harness/`. Per-program drivers MUST conform to whatever invocation contract
that harness publishes; until then, drivers declare their fixtures and expected golden paths
following §4/§5 so they are wired up trivially once the runner lands.

Each program needs **at least one** test case, and MUST cover: the happy path, every distinct
fail-code / `COMM-SUCCESS='N'` branch documented in the design doc's branch map, and the
relevant boundary values.

---

## 7. Running the suite & regenerating goldens

The harness session documents the exact commands in `test/harness/README.md`. The contract:
- `replay` mode runs every fixture, captures actual output, diffs against the committed golden,
  and **fails the build on any diff**.
- `record` mode (explicit, opt-in) regenerates goldens for intentional behavior changes.
  Regenerating is a deliberate, reviewed act — the diff in the golden files is the audit trail.
- A CI hook (consistent with the existing `pom.xml` / `build.sh`) runs `replay` on every PR.

---

## 8. Definition of done (per program)

- [ ] `doc/design/<PROGRAM>.md` exists and follows §2.
- [ ] Nondeterminism documented with an injection strategy (§2 last section, §3).
- [ ] At least one fixture per documented branch under `test/<PROGRAM>/fixtures/`.
- [ ] A golden master per fixture under `test/golden/<PROGRAM>/`.
- [ ] A driver under `test/<PROGRAM>/` conforming to the harness contract.
- [ ] The program's row in `doc/CBSA_Program_Inventory.md` coverage matrix maps every branch
      to at least one fixture (orchestrator fills this during integration).

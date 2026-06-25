# CBSA Base COBOL — Program Inventory & Work-Partition Map

This inventory classifies every program in `src/base/cobol_src/` (29 programs) by role, and
records each program's CICS transaction id, its COMMAREA copybook (the input/output seam), and
the VSAM files / Db2 tables it reads and writes. It is the **work-partitioning map** handed to
child Devin sessions building the characterization-test safety net, and (after integration) it
hosts the **coverage matrix** (§ bottom).

Source cross-references:
- Transaction ids: `etc/install/base/installjcl/BANK.csd`
- Architecture: `doc/CBSA_Architecture_guide.md`, `src/base/README.md`
- Conventions every entry must follow: `doc/SAFETY_NET_CONVENTIONS.md`

Datastore access legend: **R** read, **W** write/insert, **U** update/rewrite, **D** delete.
Persistence types: CUSTOMER & ABNDFILE are **VSAM**; ACCOUNT, PROCTRAN, CONTROL are **Db2**.

---

## Presentation (BMS) programs

These render 3270 screens and drive the business-logic programs via `EXEC CICS LINK`. They
touch no datastore directly (except via the linked program). COMMAREA for the screen is a BMS
map; the relevant data seam for testing is the COMMAREA of the program they LINK to.

| Program  | Txn  | Purpose                              | Links to (business pgm)      | Datastores (direct) |
|----------|------|--------------------------------------|------------------------------|---------------------|
| BNKMENU  | OMEN | Main menu; dispatches to other txns  | (XCTL to BNK1* screens)      | none                |
| BNK1CAC  | OCAC | Create Account screen                | CREACC                       | none                |
| BNK1CCA  | OCCA | List accounts for a customer         | INQACCCU                     | none                |
| BNK1CCS  | OCCS | Create Customer screen               | CRECUST                      | none                |
| BNK1CRA  | OCRA | Credit/Debit funds screen            | DBCRFUN                      | none                |
| BNK1DAC  | ODAC | Display / Delete Account screen      | INQACC, DELACC               | none                |
| BNK1DCS  | ODCS | Display / Delete / Amend Customer    | INQCUST, DELCUS, UPDCUST     | none                |
| BNK1TFN  | OTFN | Transfer Funds screen                | XFRFUN                       | none                |
| BNK1UAC  | OUAC | Update Account screen                | INQACC, UPDACC               | none                |

## Business-logic programs

Invoked via `EXEC CICS LINK` with a COMMAREA (no direct transaction id). The COMMAREA copybook
is the input/output seam for characterization.

| Program  | COMMAREA copybook                  | Datastores touched                                              |
|----------|------------------------------------|----------------------------------------------------------------|
| INQACC   | `cobol_copy/INQACC.cpy`            | ACCOUNT (R, Db2 cursor + direct SELECT)                         |
| INQCUST  | `cobol_copy/INQCUST.cpy`           | CUSTOMER (R, VSAM; STARTBR/READPREV browse)                    |
| INQACCCU | `cobol_copy/INQACCCU.cpy`          | ACCOUNT (R, Db2 cursor — all accounts for a customer)          |
| CREACC   | `cobol_copy/CREACC.cpy`            | CONTROL (R/U, Db2), ACCOUNT (W, Db2), PROCTRAN (W, Db2)         |
| CRECUST  | `cobol_copy/CRECUST.cpy`           | CUSTOMER (R/W/U, VSAM), PROCTRAN (W, Db2); async CRDTAGY credit check; named counter |
| UPDACC   | `cobol_copy/UPDACC.cpy`            | ACCOUNT (R/U, Db2)                                             |
| UPDCUST  | `cobol_copy/UPDCUST.cpy`           | CUSTOMER (R/U, VSAM read + rewrite)                            |
| DELACC   | `cobol_copy/DELACC.cpy`            | ACCOUNT (R/D, Db2), PROCTRAN (W, Db2)                          |
| DELCUS   | `cobol_copy/DELCUS.cpy`            | CUSTOMER (R, VSAM), PROCTRAN (W, Db2); calls DELACC per account |
| XFRFUN   | `cobol_copy/XFRFUN.cpy`            | ACCOUNT (R/U x2, Db2 — from & to), PROCTRAN (W, Db2)          |
| DBCRFUN  | `cobol_copy/PAYDBCR.cpy`           | ACCOUNT (R/U, Db2), PROCTRAN (W, Db2)                          |
| GETSCODE | `cobol_copy/GETSCODE.cpy`          | none (returns hard-coded sort code from `SORTCODE.cpy`)        |
| GETCOMPY | `cobol_copy/GETCOMPY.cpy`          | none (returns hard-coded company name)                         |
| ABNDPROC | `cobol_copy/ABNDINFO.cpy`          | ABNDFILE (W, VSAM — abend audit record)                        |

## Batch programs

| Program  | Driven by                  | COMMAREA / input | Datastores touched                                         |
|----------|----------------------------|------------------|------------------------------------------------------------|
| BANKDATA | JCL `BANKDATA.jcl` (batch) | PARM-BUFFER      | CONTROL (W/D, Db2), ACCOUNT (W/D, Db2), CUSTOMER (W, VSAM) — generates seed test data |

## Credit-agency stub programs

Driven asynchronously (Async API) by CRECUST. Data passed via **channel/container**
(`CIPCREDCHANN` / container `CIPA`) rather than a COMMAREA copybook. Each delays a random
0–3s (`EXEC CICS DELAY` seeded by `EIBTASKN`) and returns a random credit score 1–999.

| Program  | Txn  | Channel / container        | Datastores | Nondeterminism                                  |
|----------|------|----------------------------|------------|-------------------------------------------------|
| CRDTAGY1 | OCR1 | CIPCREDCHANN / CIPA        | none       | FUNCTION RANDOM (EIBTASKN seed), EXEC CICS DELAY |
| CRDTAGY2 | OCR2 | CIPCREDCHANN / CIPB (per pgm) | none    | FUNCTION RANDOM (EIBTASKN seed), EXEC CICS DELAY |
| CRDTAGY3 | OCR3 | CIPCREDCHANN / CIPC        | none       | FUNCTION RANDOM (EIBTASKN seed), EXEC CICS DELAY |
| CRDTAGY4 | OCR4 | CIPCREDCHANN / CIPD        | none       | FUNCTION RANDOM (EIBTASKN seed), EXEC CICS DELAY |
| CRDTAGY5 | OCR5 | CIPCREDCHANN / CIPE        | none       | FUNCTION RANDOM (EIBTASKN seed), EXEC CICS DELAY |

> Container suffix per agency to be confirmed by the per-program child; CRDTAGY1 uses container
> `CIPA`. The credit-check fan-out and the parent's 3-second wait (`CRECUST`) is the async
> nondeterminism documented in the CRECUST design doc.

---

## Work-partition map (child Devin sessions)

Programs are partitioned into disjoint groups (disjoint files → no merge conflicts). Each child
works on its own branch and produces design docs + characterization tests + golden masters per
`doc/SAFETY_NET_CONVENTIONS.md`.

| Group | Programs | Theme |
|-------|----------|-------|
| C1 — Account inquiry/update | INQACC, INQACCCU, UPDACC | ACCOUNT (Db2) read/update |
| C2 — Account create/delete  | CREACC, DELACC           | ACCOUNT + CONTROL + PROCTRAN (Db2) |
| C3 — Customer (VSAM)        | INQCUST, UPDCUST, CRECUST | CUSTOMER (VSAM) + credit check + named counter |
| C4 — Customer delete + funds | DELCUS, XFRFUN, DBCRFUN  | cross-datastore transfers + cascading delete |
| C5 — Utilities + abend       | GETSCODE, GETCOMPY, ABNDPROC | stateless utils + abend audit (VSAM) |
| C6 — Batch                   | BANKDATA                 | batch data generation |
| C7 — Credit-agency stubs     | CRDTAGY1, CRDTAGY2, CRDTAGY3, CRDTAGY4, CRDTAGY5 | channel/container RANDOM stubs |
| C8 — Presentation (BMS)      | BNKMENU, BNK1CAC, BNK1CCA, BNK1CCS, BNK1CRA, BNK1DAC, BNK1DCS, BNK1TFN, BNK1UAC | 3270 screen flow over linked business pgms |
| H — Cross-cutting harness    | (no program) | test runner decision + CI replay/diff harness |

---

## Coverage matrix

Built by the orchestrator in Step 5 after integrating all child branches. **Every** base COBOL
program (29/29) has a design doc (8 mandatory H2 sections per `SAFETY_NET_CONVENTIONS.md` §2), a
documented branch/decision map, ≥1 characterization fixture per documented branch (1:1 here), and
exactly one golden master per fixture. Totals: **29 programs, 271 fixtures, 271 golden masters,
29 declarative drivers.** Every fixture↔golden pair is name-matched (verified) and every golden
is JSON-valid (verified).

**Runner** column (per `test/harness/RUNNER_DECISION.md`): the primary runner is IBM **zUnit on
z/OS** against the live CICS/Db2/VSAM region (faithful execution of the heavy `EXEC CICS`/`EXEC
SQL`); an off-platform **GnuCOBOL** runner additionally executes the two stateless programs in CI
today. `replay` runs all fixtures and fails on any diff; programs with no off-platform runner are
reported `SKIP` (ready to wire to zUnit), never silently passed. Goldens are derived from static
source analysis and flagged in each file as "to be confirmed against a live region".

Legend — Runner: **GnuCOBOL** = executes off-platform in CI now (PASS); **zUnit** = replayed on
z/OS (currently `SKIP` off-platform — heavy EXEC CICS/SQL/channel).

| Program  | Group | Design doc | Branches | Fixtures | Goldens | Runner | Status |
|----------|-------|-----------|----------|----------|---------|--------|--------|
| BNKMENU  | C8 | `doc/design/BNKMENU.md`  | 14 | 14 | 14 | zUnit | complete |
| BNK1CAC  | C8 | `doc/design/BNK1CAC.md`  | 25 | 25 | 25 | zUnit | complete |
| BNK1CCA  | C8 | `doc/design/BNK1CCA.md`  | 8  | 8  | 8  | zUnit | complete |
| BNK1CCS  | C8 | `doc/design/BNK1CCS.md`  | 21 | 21 | 21 | zUnit | complete |
| BNK1CRA  | C8 | `doc/design/BNK1CRA.md`  | 15 | 15 | 15 | zUnit | complete |
| BNK1DAC  | C8 | `doc/design/BNK1DAC.md`  | 11 | 11 | 11 | zUnit | complete |
| BNK1DCS  | C8 | `doc/design/BNK1DCS.md`  | 19 | 19 | 19 | zUnit | complete |
| BNK1TFN  | C8 | `doc/design/BNK1TFN.md`  | 15 | 15 | 15 | zUnit | complete |
| BNK1UAC  | C8 | `doc/design/BNK1UAC.md`  | 17 | 17 | 17 | zUnit | complete |
| INQACC   | C1 | `doc/design/INQACC.md`   | 8  | 8  | 8  | zUnit | complete |
| INQCUST  | C3 | `doc/design/INQCUST.md`  | 6  | 6  | 6  | zUnit | complete |
| INQACCCU | C1 | `doc/design/INQACCCU.md` | 8  | 8  | 8  | zUnit | complete |
| CREACC   | C2 | `doc/design/CREACC.md`   | 12 | 12 | 12 | zUnit | complete |
| CRECUST  | C3 | `doc/design/CRECUST.md`  | 18 | 18 | 18 | zUnit | complete |
| UPDACC   | C1 | `doc/design/UPDACC.md`   | 5  | 5  | 5  | zUnit | complete |
| UPDCUST  | C3 | `doc/design/UPDCUST.md`  | 8  | 8  | 8  | zUnit | complete |
| DELACC   | C2 | `doc/design/DELACC.md`   | 6  | 6  | 6  | zUnit | complete |
| DELCUS   | C4 | `doc/design/DELCUS.md`   | 5  | 5  | 5  | zUnit | complete |
| XFRFUN   | C4 | `doc/design/XFRFUN.md`   | 9  | 9  | 9  | zUnit | complete |
| DBCRFUN  | C4 | `doc/design/DBCRFUN.md`  | 10 | 10 | 10 | zUnit | complete |
| GETSCODE | C5 | `doc/design/GETSCODE.md` | 1  | 1  | 1  | GnuCOBOL | complete (runs in CI) |
| GETCOMPY | C5 | `doc/design/GETCOMPY.md` | 1  | 1  | 1  | GnuCOBOL | complete (runs in CI) |
| ABNDPROC | C5 | `doc/design/ABNDPROC.md` | 2  | 2  | 2  | zUnit | complete |
| BANKDATA | C6 | `doc/design/BANKDATA.md` | 7  | 7  | 7  | zUnit | complete |
| CRDTAGY1 | C7 | `doc/design/CRDTAGY1.md` | 4  | 4  | 4  | zUnit | complete |
| CRDTAGY2 | C7 | `doc/design/CRDTAGY2.md` | 4  | 4  | 4  | zUnit | complete |
| CRDTAGY3 | C7 | `doc/design/CRDTAGY3.md` | 4  | 4  | 4  | zUnit | complete |
| CRDTAGY4 | C7 | `doc/design/CRDTAGY4.md` | 4  | 4  | 4  | zUnit | complete |
| CRDTAGY5 | C7 | `doc/design/CRDTAGY5.md` | 4  | 4  | 4  | zUnit | complete |
| **Total** | — | 29 docs | **271** | **271** | **271** | 2 live + 27 zUnit | **29/29** |

### How to read / maintain this matrix
- **Branches = Fixtures** for every program: each documented branch in the design doc's
  "Branch / decision map" is covered by at least one fixture (here exactly one). Adding a new
  branch to a design doc without a matching fixture is the gap this matrix surfaces.
- Regenerate the counts after any change with the fixture/golden/branch tallies (see
  `test/harness/README.md`); the CI `replay` step fails if any fixture lacks its golden.
- The two `GnuCOBOL` rows actually execute off-platform in CI; the rest are `SKIP` until wired to
  the z/OS zUnit runner, at which point their goldens are confirmed against the live region.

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

> Filled in by the orchestrator during Step 5 (after integrating child branches). One row per
> program; each documented branch must map to at least one fixture so safety-net gaps are
> visible. Until integration, cells read `pending`.

| Program  | Design doc | Branches documented | Fixtures (cases) | Golden masters | Status |
|----------|-----------|---------------------|------------------|----------------|--------|
| BNKMENU  | pending | pending | pending | pending | pending |
| BNK1CAC  | pending | pending | pending | pending | pending |
| BNK1CCA  | pending | pending | pending | pending | pending |
| BNK1CCS  | pending | pending | pending | pending | pending |
| BNK1CRA  | pending | pending | pending | pending | pending |
| BNK1DAC  | pending | pending | pending | pending | pending |
| BNK1DCS  | pending | pending | pending | pending | pending |
| BNK1TFN  | pending | pending | pending | pending | pending |
| BNK1UAC  | pending | pending | pending | pending | pending |
| INQACC   | pending | pending | pending | pending | pending |
| INQCUST  | pending | pending | pending | pending | pending |
| INQACCCU | pending | pending | pending | pending | pending |
| CREACC   | pending | pending | pending | pending | pending |
| CRECUST  | pending | pending | pending | pending | pending |
| UPDACC   | pending | pending | pending | pending | pending |
| UPDCUST  | pending | pending | pending | pending | pending |
| DELACC   | pending | pending | pending | pending | pending |
| DELCUS   | pending | pending | pending | pending | pending |
| XFRFUN   | pending | pending | pending | pending | pending |
| DBCRFUN  | pending | pending | pending | pending | pending |
| GETSCODE | pending | pending | pending | pending | pending |
| GETCOMPY | pending | pending | pending | pending | pending |
| ABNDPROC | pending | pending | pending | pending | pending |
| BANKDATA | pending | pending | pending | pending | pending |
| CRDTAGY1 | pending | pending | pending | pending | pending |
| CRDTAGY2 | pending | pending | pending | pending | pending |
| CRDTAGY3 | pending | pending | pending | pending | pending |
| CRDTAGY4 | pending | pending | pending | pending | pending |
| CRDTAGY5 | pending | pending | pending | pending | pending |

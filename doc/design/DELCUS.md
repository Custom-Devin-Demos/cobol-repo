# DELCUS

## Purpose
Deletes a bank customer and cascades the deletion to every account that customer
owns. For each owned account it links to `DELACC` (which deletes the `ACCOUNT` row
and writes a branch-delete-account audit row to `PROCTRAN`), then deletes the
`CUSTOMER` VSAM record and writes a branch-delete-customer (`ODC`) audit row to
`PROCTRAN`.

## Role
business-logic

## Transaction ID
N/A — invoked via `EXEC CICS LINK` with COMMAREA (driven by the customer-services
UI program `BNK1DCS`). No `TRANSACTION` resource is defined for `DELCUS` in
`etc/install/base/installjcl/BANK.csd` (only a `PROGRAM(DELCUS)` definition).

## COMMAREA contract
- Copybook: `src/base/cobol_copy/DELCUS.cpy`

Inputs (caller sets before the LINK):

| Field | PIC | Meaning |
|---|---|---|
| `COMM-CUSTNO` | `X(10)` | Customer number to delete. |
| `COMM-SCODE` | `X(6)` | Sort code (echoed; the program forces the region `SORTCODE` = `987654`). |

Outputs / status (program sets on return):

| Field | PIC | Meaning |
|---|---|---|
| `COMM-NAME` | `X(60)` | Echoed customer name once read (best-effort). |
| `COMM-ADDR` | `X(160)` | Echoed customer address. |
| `COMM-DOB` | `9(8)` | Echoed date of birth. |
| `COMM-CREDIT-SCORE` | `9(3)` | Echoed credit score. |
| `COMM-CS-REVIEW-DATE` | `9(8)` | Echoed credit-score review date. |
| `COMM-DEL-SUCCESS` | `X` | `Y` = customer (and cascade) deleted; `N` = failed. |
| `COMM-DEL-FAIL-CD` | `X` | Failure code when `COMM-DEL-SUCCESS = 'N'` (see Failure modes). |

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| CUSTOMER | VSAM (KSDS) | R, D | Read with UPDATE token, then `DELETE FILE`. Read indirectly first via the `INQCUST` collaborator. |
| ACCOUNT | Db2 | R, D | Not touched directly by `DELCUS`; deleted by the `DELACC` collaborator (one row per owned account). Enumerated first via the `INQACCCU` collaborator. |
| PROCTRAN | Db2 | W | One `ODA` row per deleted account (written by `DELACC`) plus one `ODC` row for the customer deletion (written by `DELCUS`). |

Collaborators (invoked via `EXEC CICS LINK`):
- `INQCUST` — reads the CUSTOMER VSAM record to confirm the customer exists.
- `INQACCCU` — returns the list (`OCCURS 1..20`) of accounts for the customer.
- `DELACC` — deletes one ACCOUNT row and writes its own `ODA` PROCTRAN row. **DELCUS
  does not inspect `DELACC`'s return COMMAREA**, so a soft `DELACC` failure (account
  already gone) is silently swallowed; a hard `DELACC` failure abends the whole task.

## Branch / decision map
| Case id | Condition | Observable result |
|---|---|---|
| `happy_path` | Customer exists; owns N (=2) accounts that all exist. | All N ACCOUNT rows deleted, CUSTOMER deleted, N `ODA` + 1 `ODC` PROCTRAN rows added. `COMM-DEL-SUCCESS='Y'`, `COMM-DEL-FAIL-CD=' '`. |
| `happy_path_no_accounts` | Customer exists; owns 0 accounts (empty result set boundary). | `DELETE-ACCOUNTS` skipped; CUSTOMER deleted, 1 `ODC` PROCTRAN row added. `COMM-DEL-SUCCESS='Y'`. |
| `customer_not_found` | `INQCUST` cannot find the customer. | Early `EXEC CICS RETURN`; no datastore change. `COMM-DEL-SUCCESS='N'`, `COMM-DEL-FAIL-CD='1'` (propagated from `INQCUST-INQ-FAIL-CD`). |
| `delacc_child_failure_mid_cascade` | Customer exists and `INQACCCU` lists an account, but that ACCOUNT row is already absent in Db2. | `DELACC` SELECT returns `+100`, sets its own `DEL-FAIL-CD='1'`, writes no `ODA` row, returns. **DELCUS ignores it and continues**: remaining accounts deleted, CUSTOMER deleted, `ODC` row added. `COMM-DEL-SUCCESS='Y'`. Characterizes that mid-cascade child soft-failures are not surfaced. |
| `proctran_insert_failure` | The `ODC` `INSERT INTO PROCTRAN` returns a non-zero SQLCODE. | `EXEC CICS ABEND` with code `HWPT`; CICS rolls the UOW back, so the net committed datastore state is unchanged from seed. No clean COMMAREA return. |

## Failure modes
- `COMM-DEL-FAIL-CD = '1'` — customer not found. Set by copying `INQCUST-INQ-FAIL-CD`
  (value `1` for a specific, non-generated customer number that misses in CUSTOMER VSAM).
  Reproduce: seed CUSTOMER without the requested `COMM-CUSTNO`.
- Abend `WPV6` — CUSTOMER VSAM read (with UPDATE) returned a non-`NORMAL`, non-`NOTFND`
  response. Reproduce: harness injects a CICS read error on CUSTOMER.
- Abend `WPV7` — CUSTOMER VSAM `DELETE FILE` returned non-`NORMAL`. Reproduce: harness
  injects a CICS delete error on CUSTOMER.
- Abend `HWPT` — `INSERT INTO PROCTRAN` for the `ODC` row returned non-zero SQLCODE.
  Reproduce: `injections.force_sql_error` on PROCTRAN INSERT (see `proctran_insert_failure`).
- Hard `DELACC` failure (delete error / `DELACC`'s own `HRAC`/`HWPT` abend) propagates and
  abends the `DELCUS` task. Soft `DELACC` failure (account already deleted, `+100`) is
  swallowed silently because DELCUS never reads `DELACC-DEL-SUCCESS`.
- Race edge: if the CUSTOMER record disappears between the `INQCUST` confirm and the
  `DEL-CUST-VSAM` read (`NOTFND`), DELCUS branches to `DCV999`, skips the `ODC` PROCTRAN
  write, and still returns `COMM-DEL-SUCCESS='Y'`. This requires concurrent mutation and is
  **not reproducible with a single deterministic static seed**, so it has no fixture; it is
  documented here for completeness.

## Nondeterminism & injection strategy
| Source | In DELCUS | Injection |
|---|---|---|
| `EXEC CICS ASKTIME` / `FORMATTIME` (PROCTRAN date/time) | `WPCD010` builds `PROC-TRAN-DATE`/`PROC-TRAN-TIME` from the clock. | Fixed instant `2020-01-01 00:00:00`, abstime `0` → `PROCTRAN_DATE="20200101"`, `PROCTRAN_TIME="000000"`. |
| `EIBTASKN` (PROCTRAN ref) | `MOVE EIBTASKN TO WS-EIBTASKN12 TO HV-PROCTRAN-REF`. | Fixed `EIBTASKN = 0000001` → `PROCTRAN_REF="000000000001"`. |
| `EXEC CICS DELAY` | `SYSIDERR` retry loops in `DEL-CUST-VSAM`. | Treated as a no-op (zero wait) by the harness; not hit on the happy path. |
| `APPLID` (`WS-APPLID`, passed to DELACC) | `EXEC CICS ASSIGN APPLID`. | Fixed literal `CICSTEST`. |
| Collaborator results (`INQCUST`, `INQACCCU`, `DELACC`) | Linked programs. | Driven deterministically by the seeded CUSTOMER / ACCOUNT state; no separate stub values required. |

`FUNCTION RANDOM` / credit-agency stubs: not used by DELCUS.

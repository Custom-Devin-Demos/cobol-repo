# DBCRFUN

## Purpose
Applies a single debit or credit to one bank account. It SELECTs the `ACCOUNT`
row, adjusts the available and actual balances by the signed `COMM-AMT`, UPDATEs
the row, and INSERTs a matching `PROCTRAN` audit row. The amount sign selects
debit vs credit and `COMM-FACILTYPE` selects "payment" vs "teller" behaviour
(payment requests, `COMM-FACILTYPE = 496`, are subject to extra guards: an
insufficient-funds check on debits and a MORTGAGE/LOAN restriction on both
debits and credits).

## Role
business-logic

## Transaction ID
N/A — invoked via `EXEC CICS LINK` with COMMAREA (driven by payment/teller UI
and integration programs). No standalone `TRANSACTION` resource is defined for
`DBCRFUN` in `etc/install/base/installjcl/BANK.csd` (only a `PROGRAM(DBCRFUN)`
definition).

## COMMAREA contract
- Copybook: `src/base/cobol_copy/PAYDBCR.cpy`

Inputs (caller sets before the LINK):

| Field | PIC | Meaning |
|---|---|---|
| `COMM-ACCNO` | `X(8)` | Account number to debit/credit. |
| `COMM-AMT` | `S9(10)V99` | Signed amount. Positive = credit, negative = debit. |
| `COMM-SORTC` | `9(6)` | Sort code (echoed; the program forces the region `SORTCODE` = `987654`). |
| `COMM-ORIGIN` | group | Origin block: `COMM-APPLID` `X(8)`, `COMM-USERID` `X(8)`, `COMM-FACILITY-NAME` `X(8)`, `COMM-NETWRK-ID` `X(8)`, `COMM-FACILTYPE` `S9(8) COMP`, FILLER `X(4)`. `COMM-FACILTYPE = 496` means a PAYMENT (vs a Teller request). For payment rows, `COMM-ORIGIN(1:14)` becomes the PROCTRAN description. |

Outputs / status (program sets on return):

| Field | PIC | Meaning |
|---|---|---|
| `COMM-AV-BAL` | `S9(10)V99` | New available balance after the update (set just before the UPDATE SQLCODE check). |
| `COMM-ACT-BAL` | `S9(10)V99` | New actual balance after the update. |
| `COMM-SUCCESS` | `X` | `Y` = applied and PROCTRAN written; `N` = failed. |
| `COMM-FAIL-CODE` | `X` | Failure code when `COMM-SUCCESS = 'N'` (see Failure modes). |

## Datastores touched
- `ACCOUNT` (Db2) — `SELECT` then `UPDATE` of one row (balances changed).
- `PROCTRAN` (Db2) — one `INSERT` (audit row) on success.

## Branch / decision map
`PREMIERE` forces `COMM-SORTC`/`DESIRED-SORT-CODE` to the region `SORTCODE`
(`987654`), seeds `COMM-SUCCESS='N'` / `COMM-FAIL-CODE='0'`, then performs
`UPDATE-ACCOUNT-DB2`:

1. **credit_teller** — `COMM-AMT` positive, `COMM-FACILTYPE` not 496. No
   guards run; balances increased; PROCTRAN `CRE` row (desc `COUNTER RECVED`);
   `COMM-SUCCESS='Y'`.
2. **credit_payment** — `COMM-AMT` positive, `COMM-FACILTYPE = 496`, account is
   not MORTGAGE/LOAN. Balances increased; PROCTRAN `PCR` row (desc =
   `COMM-ORIGIN(1:14)`); `COMM-SUCCESS='Y'`.
3. **debit_payment** — `COMM-AMT` negative, `COMM-FACILTYPE = 496`, sufficient
   funds (`avail + amt >= 0`), account not MORTGAGE/LOAN. Balances decreased;
   PROCTRAN `PDR` row (desc = `COMM-ORIGIN(1:14)`); `COMM-SUCCESS='Y'`.
4. **debit_teller_no_funds_check** — `COMM-AMT` negative, `COMM-FACILTYPE` not
   496. The insufficient-funds guard is skipped (it requires `COMM-FACILTYPE =
   496`), so the balance may go negative and the debit still succeeds; PROCTRAN
   `DEB` row (desc `COUNTER WTHDRW`).
5. **account_not_found** — SELECT returns `+100`; `COMM-FAIL-CODE='1'`; no
   UPDATE / no PROCTRAN.
6. **insufficient_funds** — debit payment where `avail + amt < 0` and
   `COMM-FACILTYPE = 496`; `COMM-FAIL-CODE='3'`; no UPDATE / no PROCTRAN.
7. **mortgage_loan_payment_restricted** — `COMM-FACILTYPE = 496` against a
   `MORTGAGE`/`LOAN` account (debit or credit); `COMM-FAIL-CODE='4'`; no UPDATE
   / no PROCTRAN.
8. **update_failure** — SELECT ok but the ACCOUNT UPDATE returns a non-zero
   SQLCODE; `COMM-FAIL-CODE='2'`; no PROCTRAN.
9. **proctran_insert_failure** — ACCOUNT updated in-flight but the PROCTRAN
   INSERT returns a non-zero SQLCODE; the program issues `EXEC CICS SYNCPOINT
   ROLLBACK` (backing out the ACCOUNT update) and returns `COMM-SUCCESS='N'`.
   (See Failure modes for the `'02'`→`'0'` truncation quirk.)
10. **boundary_exact_zero_debit** — debit payment where `avail + amt = 0`
    exactly; `WS-DIFFERENCE < 0` is false, so it succeeds and the balance lands
    on `0.00`.

## Failure modes
`COMM-FAIL-CODE` is `PIC X` (a single character):

| Value | Meaning | Datastore effect |
|---|---|---|
| `0` | Success (also the initial value). | Normal. |
| `1` | Account not found (SELECT `SQLCODE = +100`). | None. |
| `2` | SQL error on the ACCOUNT SELECT (non-`+100`) or on the ACCOUNT UPDATE. | None / update not committed. |
| `3` | Insufficient funds: debit payment (`COMM-FACILTYPE = 496`) where `available_balance + COMM-AMT < 0`. | None. |
| `4` | Payment (`COMM-FACILTYPE = 496`) against a `MORTGAGE` or `LOAN` account (debit or credit). | None. |

PROCTRAN INSERT failure: the code path does `MOVE '02' TO COMM-FAIL-CODE`, but
because the field is `PIC X` only the leading `'0'` is stored — so a PROCTRAN
insert failure returns `COMM-SUCCESS='N'` with `COMM-FAIL-CODE='0'` after a
`SYNCPOINT ROLLBACK` of the ACCOUNT update. If the ROLLBACK itself fails, the
program links `ABNDPROC` and issues `EXEC CICS ABEND ABCODE('HROL')`.

Abend handling: `EXEC CICS HANDLE ABEND LABEL(ABEND-HANDLING)` covers DB2
deadlock (`AD2Z`, diagnostics only) and VSAM RLS storm-drain abends
(`AFCR`/`AFCS`/`AFCT`, which roll back and may re-drive). These are
infrastructure conditions not reachable from COMMAREA inputs and are not
characterized with fixtures.

## Nondeterminism & injection strategy
- **Sort code**: `COMM-SORTC` is overwritten at entry from the region literal
  `SORTCODE` (`987654`, `src/base/cobol_copy/SORTCODE.cpy`); it is not an input.
- **Clock**: `PROCTRAN_DATE`/`PROCTRAN_TIME` come from `EXEC CICS
  ASKTIME`/`FORMATTIME`. Injected fixed clock `2020-01-01T00:00:00Z`
  (`ABSTIME = 0`) ⇒ `PROCTRAN_DATE = 20200101`, `PROCTRAN_TIME = 000000`.
- **Task number**: `PROCTRAN_REF` is `EIBTASKN` (12-digit). Injected
  `EIBTASKN = 0000001` ⇒ `PROCTRAN_REF = 000000000001`.
- **APPLID**: injected `CICSTEST` (used only in the abend diagnostics path).
- **SQL outcomes**: the SELECT/UPDATE/INSERT SQLCODEs are determined by the
  seeded datastore unless a fixture supplies a `force_sql_error` injection to
  exercise the `'1'`/`'2'`/PROCTRAN-failure branches deterministically.
- **RANDOM**: not used by DBCRFUN; seed `1` recorded for cross-program
  consistency.

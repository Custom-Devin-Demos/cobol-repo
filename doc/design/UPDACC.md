# UPDACC

## Purpose
Updates the amendable fields of an existing account. It `SELECT`s the `ACCOUNT` row by sort code +
account number, validates that an account type was supplied, then `UPDATE`s the row's
`ACCOUNT_TYPE`, `ACCOUNT_INTEREST_RATE` and `ACCOUNT_OVERDRAFT_LIMIT`. Balances and statement dates
are **not** amendable here (balance changes go through credit/debit programs), so no PROCTRAN audit
record is written.

## Role
business-logic.

## Transaction ID
N/A — invoked via EXEC CICS LINK with COMMAREA. Driven by presentation program BNK1UAC (txn `OUAC`,
Update Account), which first calls INQACC to populate the screen.

## COMMAREA contract
- Copybook: `src/base/cobol_copy/UPDACC.cpy`.
- Inputs (set by caller before the LINK):
  - `COMM-ACCNO` PIC 9(8) — account number to update (matched with the fixed sort code `987654`).
  - `COMM-ACC-TYPE` PIC X(8) — new account type (must be non-blank / not start with a space).
  - `COMM-INT-RATE` PIC 9(4)V99 — new interest rate.
  - `COMM-OVERDRAFT` PIC 9(8) — new overdraft limit.
  - (Other fields are echoed back from the row after the update; `COMM-SCODE` is overwritten with the
    hard-coded `SORTCODE` = `987654`.)
- Outputs (on success, refreshed from the updated row): `COMM-EYE`, `COMM-CUSTNO`, `COMM-SCODE`,
  `COMM-ACCNO`, `COMM-ACC-TYPE`, `COMM-INT-RATE`, `COMM-OPENED` (`DDMMYYYY`), `COMM-OVERDRAFT`,
  `COMM-LAST-STMT-DT`, `COMM-NEXT-STMT-DT`, `COMM-AVAIL-BAL` S9(10)V99, `COMM-ACTUAL-BAL` S9(10)V99.
  Note: available/actual balances are read from the existing row and echoed unchanged — UPDACC never
  modifies them.
- Status / return field:
  - `COMM-SUCCESS` PIC X — `Y` when the row was found, the type was valid, and the UPDATE succeeded;
    `N` otherwise. There is **no** numeric fail-code field on this COMMAREA.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|-----------|------|------------------------|-------|
| ACCOUNT   | Db2  | R, U | `SELECT` by sort code + account number, then `UPDATE` of `ACCOUNT_TYPE`, `ACCOUNT_INTEREST_RATE`, `ACCOUNT_OVERDRAFT_LIMIT` on the same key. No insert/delete; no PROCTRAN write. |

## Branch / decision map
| Branch id | Condition | Observable outcome |
|-----------|-----------|--------------------|
| `happy_path` | Row exists (SELECT `SQLCODE 0`), `COMM-ACC-TYPE` non-blank, UPDATE `SQLCODE 0` | Row's type/interest-rate/overdraft updated to the supplied values; COMMAREA refreshed from the row; `COMM-SUCCESS='Y'`. `datastore_after` shows the changed row (balances/dates unchanged). |
| `account_not_found` | SELECT returns `SQLCODE NOT = 0` (e.g. `+100`) | `COMM-SUCCESS='N'`; `GO TO UAD999`; no UPDATE. ACCOUNT unchanged. |
| `invalid_account_type` | SELECT ok, but `COMM-ACC-TYPE = SPACES` or `COMM-ACC-TYPE(1:1) = ' '` | `COMM-SUCCESS='N'`; no UPDATE. ACCOUNT unchanged. |
| `update_sqlcode_failure` | SELECT ok, type valid, but UPDATE returns `SQLCODE NOT = 0` | `COMM-SUCCESS='N'`; `GO TO UAD999`. Update did not commit; ACCOUNT unchanged. |
| `boundary_max_overdraft` | Existing row, type valid, overdraft set to the field maximum `99999999` (`9(8)`), interest rate at max `9999.99` | UPDATE succeeds; row reflects the maxed values; `COMM-SUCCESS='Y'`. Boundary of the amendable numeric fields. |

> Boundary note: available/actual balances and the overdraft *vs* balance relationship are NOT
> validated or changed by UPDACC (balances are immutable here), so there is no balance/overdraft
> limit branch inside this program — the only numeric boundary it exercises is the overdraft/interest
> field width. Presentation-layer validation is assumed upstream.

## Failure modes
- **Account not found** — SELECT `SQLCODE NOT = 0`; `COMM-SUCCESS='N'`, no update. Reproduced by
  seeding ACCOUNT without the requested key (`account_not_found`).
- **Invalid account type** — blank / leading-space `COMM-ACC-TYPE`; `COMM-SUCCESS='N'`, no update
  (`invalid_account_type`).
- **UPDATE SQLCODE failure** — non-zero SQLCODE on the UPDATE; `COMM-SUCCESS='N'`
  (`update_sqlcode_failure`, via a forced SQLCODE). Unlike INQACC/INQACCCU, UPDACC has **no**
  `EXEC CICS HANDLE ABEND` and does **not** LINK ABNDPROC — every error path simply sets
  `COMM-SUCCESS='N'` and returns normally.

## Nondeterminism & injection strategy
- **`EXEC CICS ASKTIME` / `FORMATTIME`** (`POPULATE-TIME-DATE`) — defined but **not performed** on any
  path in the current code; no clock value leaks into outputs. (Injected fixed instant
  `2020-01-01 00:00:00` is declared for consistency but is inert here.)
- **`EXEC CICS ASSIGN APPLID`** — not used. **`EIBTASKN`** — referenced only in declared working
  storage; injected `0000001` for consistency, inert.
- No `FUNCTION RANDOM`, no `EXEC CICS DELAY`, no named counters, no abend handler. The program is a
  pure deterministic function of the seeded ACCOUNT row + the input COMMAREA.
- The `update_sqlcode_failure` branch requires the harness to force a non-zero `SQLCODE` on the
  UPDATE (`injections.sql_force`), documented in that fixture.

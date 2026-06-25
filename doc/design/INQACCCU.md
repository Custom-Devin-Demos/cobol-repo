# INQACCCU

## Purpose
Lists every account belonging to a customer. Given a customer number it first confirms the
customer exists (by LINKing to `INQCUST`), then reads all `ACCOUNT` rows for that customer + the
fixed sort code through a Db2 cursor (`ACC-CURSOR`), returning up to 20 account detail entries in
the COMMAREA array.

## Role
business-logic.

## Transaction ID
N/A — invoked via EXEC CICS LINK with COMMAREA. Driven by presentation program BNK1CCA (txn
`OCCA`, List accounts for a customer).

## COMMAREA contract
- Copybook: `src/base/cobol_copy/INQACCCU.cpy`.
- Inputs:
  - `CUSTOMER-NUMBER` PIC 9(10) — the customer whose accounts are requested.
- Outputs:
  - `NUMBER-OF-ACCOUNTS` PIC S9(8) BINARY — count of account entries returned (0–20); also the
    `OCCURS DEPENDING ON` count for the `ACCOUNT-DETAILS` table.
  - `ACCOUNT-DETAILS` OCCURS 1 TO 20 DEPENDING ON `NUMBER-OF-ACCOUNTS` — per account: `COMM-EYE`
    X(4), `COMM-CUSTNO` X(10), `COMM-SCODE` X(6), `COMM-ACCNO` 9(8), `COMM-ACC-TYPE` X(8),
    `COMM-INT-RATE` 9(4)V99, `COMM-OPENED` 9(8) (`DDMMYYYY`), `COMM-OVERDRAFT` 9(8),
    `COMM-LAST-STMT-DT` 9(8), `COMM-NEXT-STMT-DT` 9(8), `COMM-AVAIL-BAL` S9(10)V99,
    `COMM-ACTUAL-BAL` S9(10)V99.
- Status / return fields:
  - `COMM-SUCCESS` PIC X — `Y` on success (including the legitimate zero-accounts case), `N` on any
    failure.
  - `COMM-FAIL-CODE` PIC X — initialized `'0'`; set to a digit identifying the failure (see map).
  - `CUSTOMER-FOUND` PIC X — `Y`/`N`; internal flag, also forced `N` on Db2 failures.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|-----------|------|------------------------|-------|
| ACCOUNT   | Db2  | R | `ACC-CURSOR` OPEN/FETCH(loop, max 20)/CLOSE, keyed on `ACCOUNT_CUSTOMER_NUMBER` + sort code. |
| CUSTOMER  | VSAM | R (indirect) | Existence check via `EXEC CICS LINK PROGRAM('INQCUST')`; INQACCCU does not touch the file directly. |
| ABNDFILE  | VSAM | W (indirect) | Only if a `SYNCPOINT ROLLBACK` after a Db2 failure itself fails — then LINK ABNDPROC + abend `HROL`. |

## Branch / decision map
| Branch id | Condition | Observable outcome |
|-----------|-----------|--------------------|
| `happy_path` | Customer exists, has 1..20 accounts; OPEN/FETCH/CLOSE all ok | `ACCOUNT-DETAILS(1..n)` filled in cursor order; `NUMBER-OF-ACCOUNTS = n`; `COMM-SUCCESS='Y'`; `COMM-FAIL-CODE='0'`. |
| `empty_result` | Customer exists but has zero accounts; first FETCH returns `SQLCODE +100` | `NUMBER-OF-ACCOUNTS = 0`; `COMM-SUCCESS='Y'`; `COMM-FAIL-CODE='0'`. ACCOUNT unchanged. |
| `boundary_max_accounts` | Customer has >20 accounts | Loop stops at the 20-row cap; `NUMBER-OF-ACCOUNTS = 20`; rows 21+ not returned; `COMM-SUCCESS='Y'`. |
| `fail_code_1` | Customer not found — `INQCUST` returns `INQCUST-INQ-SUCCESS NOT = 'Y'` | `CUSTOMER-FOUND='N'`; `COMM-SUCCESS='N'`; `COMM-FAIL-CODE='1'`; `NUMBER-OF-ACCOUNTS=0`; returns before touching the cursor. |
| `customer_number_zero` | `CUSTOMER-NUMBER = 0` (or `9999999999`) | `CUSTOMER-CHECK` short-circuits to `CUSTOMER-FOUND='N'` without LINKing INQCUST; then same as `fail_code_1` (`COMM-FAIL-CODE='1'`). |
| `fail_code_2` | Cursor OPEN returns `SQLCODE NOT = 0` | `COMM-SUCCESS='N'`, `CUSTOMER-FOUND='N'`, `COMM-FAIL-CODE='2'`, `NUMBER-OF-ACCOUNTS=0`; `SYNCPOINT ROLLBACK`; returns. |
| `fail_code_3` | A FETCH returns `SQLCODE NOT = 0` and `NOT = +100` | `COMM-SUCCESS='N'`, `CUSTOMER-FOUND='N'`, `NUMBER-OF-ACCOUNTS=0`, `COMM-FAIL-CODE='3'`; `SYNCPOINT ROLLBACK`; returns. |
| `fail_code_4` | Cursor CLOSE returns `SQLCODE NOT = 0` | `COMM-SUCCESS='N'`, `CUSTOMER-FOUND='N'`, `COMM-FAIL-CODE='4'`; `SYNCPOINT ROLLBACK`; returns. |

## Failure modes
- **`COMM-FAIL-CODE='1'`** — customer not found (INQCUST said no, or the short-circuit values
  `0`/`9999999999`). Soft failure returned to caller; reproduced by seeding CUSTOMER without the
  requested customer (or by passing `0`).
- **`COMM-FAIL-CODE='2'/'3'/'4'`** — Db2 OPEN / FETCH / CLOSE failure respectively. Each runs
  `CHECK-FOR-STORM-DRAIN-DB2` (SQLCODE `923`), sets the fail code and `COMM-SUCCESS='N'`, then issues
  `EXEC CICS SYNCPOINT ROLLBACK` and returns to the caller. Reproduced by forcing a non-zero SQLCODE
  on the respective cursor operation.
- **Rollback failure / abend** — if the `SYNCPOINT ROLLBACK` after a Db2 failure itself returns a
  non-NORMAL RESP, the program links `ABNDPROC` and abends `HROL`. Caught abends in `ABEND-HANDLING`:
  `AD2Z` (Db2 deadlock, diagnostics only), VSAM RLS `AFCR`/`AFCS`/`AFCT` (storm drain → rollback,
  `COMM-SUCCESS='N'`, RETURN); otherwise re-abend with the original code. These secondary failures
  require injected abends and are documented but not exercised (no live region).

## Nondeterminism & injection strategy
- **`EXEC CICS ASKTIME` / `FORMATTIME`** (`POPULATE-TIME-DATE`) — reached only on the rollback-failure
  abend path. Injected fixed instant `2020-01-01 00:00:00`, abstime `0`.
- **`EXEC CICS ASSIGN APPLID`** — fixed literal `CICSTEST`. **`EIBTASKN`** = `0000001`; **`EIBTRNID`**
  fixed to the driving transaction id.
- **`EXEC CICS LINK PROGRAM('INQCUST')`** — INQCUST reads CUSTOMER (VSAM). For characterization the
  customer existence result is driven deterministically by the seeded `CUSTOMER` table (and INQCUST's
  own stubbed/golden behavior). The `CUSTOMER-NUMBER = 0 / 9999999999` short-circuits avoid the LINK
  entirely.
- No `FUNCTION RANDOM`, no `EXEC CICS DELAY`, no named counters. Account values are deterministic
  functions of the seeded ACCOUNT rows; cursor order is `ACCOUNT_NUMBER` implied (no ORDER BY — the
  harness must seed rows in a fixed, documented order and treat that as the recorded order).
- SQLCODE-failure branches (`fail_code_2/3/4`) require the harness to force a specific `SQLCODE` on a
  named cursor operation (`injections.sql_force`), documented per-fixture.

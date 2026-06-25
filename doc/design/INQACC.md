# INQACC

## Purpose
Account inquiry. Given a single account number (and the fixed installation sort code), it
retrieves the matching `ACCOUNT` row from Db2 and returns its full details to the caller through
the COMMAREA. A special account number of `99999999` is treated as "give me the highest-numbered
(last) account for this sort code" and is satisfied by a different single-row `SELECT`.

## Role
business-logic.

## Transaction ID
N/A — invoked via EXEC CICS LINK with COMMAREA. Driven by presentation programs BNK1DAC (txn
`ODAC`, Display/Delete Account) and BNK1UAC (txn `OUAC`, Update Account).

## COMMAREA contract
- Copybook: `src/base/cobol_copy/INQACC.cpy` (01 `INQACC-COMMAREA`).
- Inputs (set by caller before the LINK):
  - `INQACC-ACCNO` PIC 9(8) — account number to read; `99999999` selects the last account.
  - (`INQACC-SCODE` is effectively an output: the program always overwrites the working sort code
    with the hard-coded `SORTCODE` = `987654` from `SORTCODE.cpy`, so the read is keyed on
    `987654` + `INQACC-ACCNO`.)
- Outputs (set on return when an account is found):
  - `INQACC-EYE` PIC X(4) — eyecatcher `ACCT`.
  - `INQACC-CUSTNO` PIC 9(10) — owning customer number.
  - `INQACC-SCODE` PIC 9(6) — sort code (`987654`).
  - `INQACC-ACCNO` PIC 9(8) — account number.
  - `INQACC-ACC-TYPE` PIC X(8) — account type.
  - `INQACC-INT-RATE` PIC 9(4)V99 — interest rate.
  - `INQACC-OPENED` PIC 9(8) — opened date as `DDMMYYYY`.
  - `INQACC-OVERDRAFT` PIC 9(8) — overdraft limit.
  - `INQACC-LAST-STMT-DT` PIC 9(8) — last statement date `DDMMYYYY`.
  - `INQACC-NEXT-STMT-DT` PIC 9(8) — next statement date `DDMMYYYY`.
  - `INQACC-AVAIL-BAL` PIC S9(10)V99 — available balance.
  - `INQACC-ACTUAL-BAL` PIC S9(10)V99 — actual balance.
- Status / return fields:
  - `INQACC-SUCCESS` PIC X — `Y` when an account row was found and returned; `N` when the row was
    not found (the Db2 FETCH returned `SQLCODE +100`, leaving `ACCOUNT-TYPE` as spaces) or when a
    handled VSAM RLS storm-drain abend occurred. There is **no** numeric fail-code field on this
    COMMAREA — only the `Y`/`N` success flag.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|-----------|------|------------------------|-------|
| ACCOUNT   | Db2  | R | Read via `ACC-CURSOR` (OPEN/FETCH/CLOSE) keyed on sort code + account number; the `99999999` path instead uses a single `SELECT ... ORDER BY ACCOUNT_NUMBER DESC FETCH FIRST 1 ROW ONLY`. |
| ABNDFILE  | VSAM | W (indirect) | Only on a SQLCODE / abend path: `EXEC CICS LINK PROGRAM('ABNDPROC')` writes one abend-audit record before the program abends. |

## Branch / decision map
| Branch id | Condition | Observable outcome |
|-----------|-----------|--------------------|
| `happy_path` | `INQACC-ACCNO` matches an existing row; cursor OPEN/FETCH/CLOSE all `SQLCODE 0` | All output fields populated from the row; `INQACC-SUCCESS = 'Y'`. ACCOUNT unchanged. |
| `account_not_found` | Cursor OPEN ok, FETCH returns `SQLCODE +100` | `OUTPUT-DATA` re-initialized (type = spaces) with only sort code + requested number set; `INQACC-SUCCESS = 'N'`. ACCOUNT unchanged. |
| `happy_read_last` | `INQACC-ACCNO = 99999999`; `GET-LAST-ACCOUNT-DB2` SELECT returns the highest-numbered account for the sort code | Output fields populated from that row; `INQACC-SUCCESS = 'Y'`. |
| `boundary_max_balance` | Existing account whose balances/overdraft sit at field maxima (`S9(10)V99`, overdraft `9(8)`) | Values returned intact (sign, scale, leading zeros preserved); `INQACC-SUCCESS = 'Y'`. |
| `open_cursor_sqlcode_failure` | Cursor OPEN returns `SQLCODE NOT = 0` | Storm-drain check, LINK ABNDPROC (writes ABNDFILE), then `EXEC CICS ABEND ABCODE('HRAC')`. COMMAREA not updated. |
| `fetch_sqlcode_failure` | FETCH returns `SQLCODE NOT = 0` and `NOT = +100` | Storm-drain check, LINK ABNDPROC, `EXEC CICS ABEND ABCODE('HRAC')`. |
| `close_cursor_sqlcode_failure` | Cursor CLOSE returns `SQLCODE NOT = 0` | LINK ABNDPROC, `EXEC CICS ABEND ABCODE('HRAC')`. |
| `read_last_sqlcode_failure` | `INQACC-ACCNO = 99999999` and the single SELECT returns `SQLCODE NOT = 0` (incl. `+100` not-found) | LINK ABNDPROC, `EXEC CICS ABEND ABCODE('HNCS')`. |

## Failure modes
- **Not found** — the only "soft" failure surfaced to the caller: `INQACC-SUCCESS = 'N'` (FETCH
  `+100`). Reproduced by seeding ACCOUNT without the requested key (`account_not_found`).
- **SQLCODE != 0 on OPEN / FETCH / CLOSE** — hard failure: routes through `CHECK-FOR-STORM-DRAIN-DB2`
  (SQLCODE `923` = "DB2 Connection lost"), links `ABNDPROC` to write an ABNDFILE audit record, then
  issues `EXEC CICS ABEND ABCODE('HRAC') CANCEL NODUMP`. Reproduced by forcing a non-zero SQLCODE on
  the respective cursor operation (`*_sqlcode_failure` fixtures).
- **SQLCODE != 0 on the last-account SELECT** — abend `HNCS` (named-counter/last-account path),
  again after a LINK to `ABNDPROC` (`read_last_sqlcode_failure`).
- **VSAM RLS abends** (`AFCR`/`AFCS`/`AFCT`) and **Db2 deadlock** (`AD2Z`) are caught by
  `ABEND-HANDLING`. RLS abends set `WS-STORM-DRAIN='Y'`, attempt `SYNCPOINT ROLLBACK`, set
  `INQACC-SUCCESS='N'` and `EXEC CICS RETURN`; everything else re-abends with the original code.
  These require an injected abend and are documented but not exercised by a fixture (no Db2/VSAM
  region available off-platform).

## Nondeterminism & injection strategy
- **`EXEC CICS ASKTIME` / `FORMATTIME`** (`POPULATE-TIME-DATE`) — only reached on an abend path when
  building the ABNDFILE record (`ABND-DATE`, `ABND-TIME`, `ABND-UTIME-KEY`). Injected with the fixed
  instant `2020-01-01 00:00:00`, abstime `0`, per conventions §3.
- **`EXEC CICS ASSIGN APPLID`** — injected fixed literal `CICSTEST`.
- **`EIBTASKN`** — injected `0000001`; **`EIBTRNID`** fixed to the driving transaction id.
- The account-data values themselves are deterministic functions of the seeded ACCOUNT rows.
- No `FUNCTION RANDOM`, no `EXEC CICS DELAY`, no named-counter allocation (the `99999999` path only
  reads the last account; it does not allocate). The named-counter working storage is populated but
  never used to mutate state.
- SQLCODE-failure branches are not reachable from data alone; the harness must support forcing a
  specific `SQLCODE` on a named Db2 operation (`injections.sql_force`). This is documented per-fixture.

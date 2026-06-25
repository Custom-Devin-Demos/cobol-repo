# XFRFUN

## Purpose
Transfers a positive amount of funds between two accounts in the same bank. It
`SELECT`s and `UPDATE`s the FROM account and the TO account in Db2 (debiting the
FROM, crediting the TO) and, on success, `INSERT`s a single `TFR` audit row into
`PROCTRAN`. On any partial failure it rolls the unit of work back.

## Role
business-logic

## Transaction ID
N/A — invoked via `EXEC CICS LINK` with COMMAREA (driven by the funds-transfer UI
program `BNK1TFN`). No `TRANSACTION` resource is defined for `XFRFUN` in
`etc/install/base/installjcl/BANK.csd` (only a `PROGRAM(XFRFUN)` definition).

## COMMAREA contract
- Copybook: `src/base/cobol_copy/XFRFUN.cpy`

Inputs:

| Field | PIC | Meaning |
|---|---|---|
| `COMM-FACCNO` | `9(8)` | FROM account number (debited). |
| `COMM-FSCODE` | `9(6)` | FROM sort code. **Overwritten** at entry with the region `SORTCODE` (`987654`). |
| `COMM-TACCNO` | `9(8)` | TO account number (credited). |
| `COMM-TSCODE` | `9(6)` | TO sort code. **Overwritten** at entry with the region `SORTCODE` (`987654`). |
| `COMM-AMT` | `S9(10)V99` | Amount to transfer; must be `> 0`. |

Outputs / status:

| Field | PIC | Meaning |
|---|---|---|
| `COMM-FAVBAL` | `S9(10)V99` | FROM available balance after debit. |
| `COMM-FACTBAL` | `S9(10)V99` | FROM actual balance after debit. |
| `COMM-TAVBAL` | `S9(10)V99` | TO available balance after credit. |
| `COMM-TACTBAL` | `S9(10)V99` | TO actual balance after credit. |
| `COMM-FAIL-CODE` | `X` | Failure code (see Failure modes); not reset on success (echoes the caller's input, conventionally space). |
| `COMM-SUCCESS` | `X` | `Y` = transfer committed; `N` = failed. |

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| ACCOUNT | Db2 | R, U | Two rows: `SELECT` + `UPDATE` of the FROM account (debit) and the TO account (credit). |
| PROCTRAN | Db2 | W | One `TFR` row written only after both ACCOUNT updates succeed. |

The lower account number is processed first (`COMM-FACCNO < COMM-TACCNO` → FROM then
TO; otherwise TO then FROM) to keep a consistent locking order; the observable
committed result is identical either way.

## Branch / decision map
| Case id | Condition | Observable result |
|---|---|---|
| `happy_path` | Both accounts exist; `COMM-AMT > 0`. | FROM debited, TO credited, one `TFR` PROCTRAN row, `COMM-SUCCESS='Y'`, balances returned. |
| `negative_amount` | `COMM-AMT <= 0` (boundary at exactly `0`). | Immediate exit, no datastore access. `COMM-SUCCESS='N'`, `COMM-FAIL-CODE='4'`. |
| `from_account_not_found` | FROM `SELECT` returns `+100`. | `ROLLBACK`, clean return. `COMM-SUCCESS='N'`, `COMM-FAIL-CODE='1'`. No datastore change. |
| `to_account_not_found` | FROM updates OK, TO `SELECT` returns `+100`. | Two `ROLLBACK`s back out the FROM debit, clean return. `COMM-SUCCESS='N'`, `COMM-FAIL-CODE='2'`. ACCOUNT unchanged; `COMM-FAVBAL/COMM-FACTBAL` carry the (rolled-back) debited values. |
| `same_account` | `COMM-FACCNO = COMM-TACCNO` (sort codes are forced equal). | `EXEC CICS ABEND ABCODE('SAME')`; UOW backed out. No clean return. |
| `update_failure` | FROM `SELECT` OK but FROM `UPDATE` returns non-zero, non-`+100` SQLCODE → `COMM-FAIL-CODE='3'`. | Falls into the non-`'1'` branch → `EXEC CICS ABEND ABCODE('FROM')`; UOW backed out. |
| `proctran_insert_failure` | Both ACCOUNT updates OK but the `TFR` `INSERT INTO PROCTRAN` returns non-zero SQLCODE. | `EXEC CICS ABEND ABCODE('WPCD')`; UOW (both updates) backed out. |
| `boundary_exact_zero_from_balance` | FROM balance equals `COMM-AMT`. | FROM balance lands exactly on `0.00`; `COMM-SUCCESS='Y'`. |
| `boundary_overdraft_negative` | `COMM-AMT` exceeds the FROM balance. | XFRFUN performs **no** funds/overdraft check: FROM balance goes negative and the transfer still succeeds (`COMM-SUCCESS='Y'`). Characterizes the absence of an insufficient-funds guard. |

## Failure modes
- `COMM-FAIL-CODE='1'` — FROM account not found (`SELECT` SQLCODE `+100`). Clean
  `COMM-SUCCESS='N'` return after `ROLLBACK`.
- `COMM-FAIL-CODE='2'` — TO account not found (`SELECT` SQLCODE `+100`). Clean
  `COMM-SUCCESS='N'` return after rolling back the FROM debit.
- `COMM-FAIL-CODE='3'` — general SQL error on a `SELECT`/`UPDATE` (SQLCODE non-zero,
  non-`+100`). This does **not** return cleanly: it abends `FROM` or `TO`.
- `COMM-FAIL-CODE='4'` — non-positive `COMM-AMT`. Clean `COMM-SUCCESS='N'` return.
- Abend `SAME` — FROM and TO are the same account.
- Abend `FROM` / `TO` — unrecoverable SQL error updating the respective account.
- Abend `HROL` — a `SYNCPOINT ROLLBACK` itself failed.
- Abend `WPCD` — the `TFR` `INSERT INTO PROCTRAN` failed; the whole transfer is
  backed out.
- There is **no** insufficient-funds / overdraft-limit failure path: overdrawing is
  permitted (see `boundary_overdraft_negative`).

## Nondeterminism & injection strategy
| Source | In XFRFUN | Injection |
|---|---|---|
| `EXEC CICS ASKTIME` / `FORMATTIME` (PROCTRAN date/time) | `WTPD010`. | Fixed instant `2020-01-01 00:00:00`, abstime `0` → `PROCTRAN_DATE="20200101"`, `PROCTRAN_TIME="000000"`. |
| `EIBTASKN` (PROCTRAN ref) | `MOVE EIBTASKN TO WS-EIBTASKN12 TO HV-PROCTRAN-REF`. | Fixed `EIBTASKN = 0000001` → `PROCTRAN_REF="000000000001"`. |
| `SORTCODE` (forced over the input sort codes) | `MOVE SORTCODE TO COMM-FSCODE COMM-TSCODE`. | Region literal `987654` (per `SORTCODE.cpy`). |
| `APPLID` | `EXEC CICS ASSIGN APPLID` in abend paths. | Fixed literal `CICSTEST`. |
| `DB2-DEADLOCK-RETRY` / storm-drain (`CHECK-FOR-STORM-DRAIN-DB2`) | Retry/deadlock handling. | Not exercised by the fixtures; harness treats SQLCODE deterministically per injection. |

`FUNCTION RANDOM` / credit-agency stubs: not used by XFRFUN.

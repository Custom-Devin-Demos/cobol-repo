# BNK1CRA

## Purpose
BNK1CRA is the Credit/Debit-funds presentation program. It displays the BMS map (`BNK1CR` in
mapset `BNK1CRM`), receives an account number, a sign (+/-) and an amount, validates them, then
issues `EXEC CICS LINK PROGRAM('DBCRFUN')` to apply the credit or debit. It formats the updated
balance / result message back onto the screen.

## Role
presentation (BMS)

## Transaction ID
OCRA (verified from source + inventory). Linked business-logic program: `DBCRFUN` (COMMAREA
copybook `PAYDBCR.cpy`).

## COMMAREA contract
- Copybook: `src/base/cobol_copy/PAYDBCR.cpy` (LINK target COMMAREA). Data seam = BMS map
  `BNK1CR` + this COMMAREA.
- Inputs (screen -> validated -> COMMAREA):
  - `ACCNOI` PIC X — account number; numeric, non-zero.
  - sign field — must be `+` or `-` when supplied.
  - `AMOUNTI` — amount; numeric, no embedded spaces, at most one decimal point.
- COMMAREA sent (golden `DBCRFUN-COMMAREA-SENT`): account number, signed amount, eyecatcher.
- Outputs (screen): `MESSAGEO`; on success the updated balance.
- Status fields returned by DBCRFUN: `COMM-SUCCESS` PIC X, `COMM-FAIL-CODE` PIC X.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none direct) | — | — | DBCRFUN (LINK target) reads/updates ACCOUNT and writes PROCTRAN (Db2). Stubbed here. |

## Branch / decision map
| Case id | Trigger | Observable result |
|---|---|---|
| `happy_path` | Valid account + amount; `SUCCESS='Y'` | "Amount successfully applied to the account." + balance. LINK issued. |
| `account_non_numeric` | `ACCNOI` non-numeric | Account-number error; no LINK. |
| `account_zero` | `ACCNOI` zero | Account-number error; no LINK. |
| `sign_missing` | sign not `+`/`-` | Sign error; no LINK. |
| `amount_non_numeric` | `AMOUNTI` non-numeric | Amount error; no LINK. |
| `amount_blank` | `AMOUNTI` blank | Amount error; no LINK. |
| `amount_embedded_space` | `AMOUNTI` has embedded space | Amount-format error; no LINK. |
| `amount_two_points` | `AMOUNTI` has two decimal points | Amount-format error; no LINK. |
| `boundary_debit` | Large debit at balance boundary; `SUCCESS='Y'` | Debit applied, balance formatted. LINK issued. |
| `fail_code_1` | DBCRFUN `SUCCESS='N'`, `FAIL-CODE='1'` | "Sorry but the ACCOUNT no was not found for SORTCODE <SC>. Amount not applied." |
| `fail_code_2` | `FAIL-CODE='2'` | "Sorry but the AMOUNT could not be applied due to an unexpected error." |
| `fail_code_3` | `FAIL-CODE='3'` | "Sorry insufficient funds available to process the request." |
| `fail_code_other` | `FAIL-CODE` any other value | "Sorry but the AMOUNT could not be applied due to an unexpected error. <CODE>" |
| `pf3_return_menu` | `EIBAID = DFHPF3` | Returns to main menu; no LINK. |
| `invalid_key` | any unhandled AID | "Invalid key pressed."; no LINK. |

## Failure modes
- Local validation: non-numeric/zero account, missing sign, or malformed amount sets the screen
  message and suppresses the LINK. Reproduce per fixture field value.
- Collaborator failure: DBCRFUN returns `COMM-SUCCESS='N'` with `COMM-FAIL-CODE` in
  {`1`,`2`,`3`,other}; each maps to the exact message above. Reproduce via `STUB-DBCRFUN`.
- Hard CICS failure: drives shared ABEND handler; not characterized.

## Nondeterminism & injection strategy
- `EXEC CICS ASKTIME` + `FORMATTIME` for screen date/time: fixed clock `2020-01-01 00:00:00 UTC`.
- `EIBTASKN`: fixed `0000001`. `APPLID`: fixed `CICSTEST`.
- The post-update balance returned by DBCRFUN is real-world state; stubbed with a fixed value via
  `STUB-DBCRFUN`.
- `EIBAID`: controlled test input. No `FUNCTION RANDOM`, no `EXEC CICS DELAY`.

# BNK1TFN

## Purpose
BNK1TFN is the Transfer-Funds presentation program. It displays the BMS map (`BNK1TF` in
mapset `BNK1TFM`), receives a from-account, a to-account and an amount, validates them, then
issues `EXEC CICS LINK PROGRAM('XFRFUN')` to move funds between the two accounts. It formats the
result message back onto the screen.

## Role
presentation (BMS)

## Transaction ID
OTFN (verified from source + inventory). Linked business-logic program: `XFRFUN`.

## COMMAREA contract
- Copybook: `src/base/cobol_copy/XFRFUN.cpy` (LINK target COMMAREA). Data seam = BMS map
  `BNK1TF` + this COMMAREA.
- Inputs (screen -> validated -> COMMAREA): `FACCNOI` from-account (numeric, non-zero),
  `TACCNOI` to-account (numeric, non-zero, must differ from from-account), `AMOUNTI` amount
  (numeric, positive).
- COMMAREA sent (golden `XFRFUN-COMMAREA-SENT`): from-account, to-account, amount, eyecatcher.
- Outputs (screen): `MESSAGEO`; on success the post-transfer balances/confirmation.
- Status fields returned by XFRFUN: `COMM-SUCCESS` PIC X ('Y'/'N'), `COMM-FAIL-CODE` PIC X.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none direct) | — | — | XFRFUN (LINK target) reads/updates ACCOUNT twice (from & to) and writes PROCTRAN (Db2). Stubbed here. |

## Branch / decision map
| Case id | Trigger | Observable result |
|---|---|---|
| `happy_path` | Valid accounts + amount; `SUCCESS='Y'` | "Transfer successfully applied." LINK issued. |
| `from_account_non_numeric` | `FACCNOI` non-numeric | From-account error; no LINK. |
| `from_account_zero` | `FACCNOI` zero | From-account error; no LINK. |
| `to_account_non_numeric` | `TACCNOI` non-numeric | To-account error; no LINK. |
| `accounts_equal` | from == to | "accounts must differ" error; no LINK. |
| `amount_blank` | `AMOUNTI` blank | Amount error; no LINK. |
| `amount_not_positive` | `AMOUNTI` <= 0 | Amount-must-be-positive error; no LINK. |
| `fail_code_1` | XFRFUN `SUCCESS='N'`, `FAIL-CODE='1'` | "Sorry the FROM ACCOUNT no was not found. Transfer not applied." |
| `fail_code_2` | `FAIL-CODE='2'` | "Sorry the TO ACCOUNT no was not found. Transfer not applied." |
| `fail_code_3` | `FAIL-CODE='3'` | "Sorry but the transfer could not be applied due to an unexpected error." |
| `fail_code_4` | `FAIL-CODE='4'` | "Please supply an amount greater than zero." |
| `fail_code_other` | `FAIL-CODE` any other value | "Sorry but the transfer could not be applied due to an error." |
| `link_success_indeterminate` | LINK returns neither clean success nor a known fail-code | "Sorry but the transfer could not be applied unable to determine success." |
| `pf3_return_menu` | `EIBAID = DFHPF3` | Returns to main menu; no LINK. |
| `invalid_key` | any unhandled AID | "Invalid key pressed."; no LINK. |

## Failure modes
- Local validation: non-numeric/zero accounts, equal accounts, blank/non-positive amount -> error
  message, no LINK. Reproduce per fixture field value.
- Collaborator failure: XFRFUN returns `COMM-SUCCESS='N'` with `COMM-FAIL-CODE` in
  {`1`,`2`,`3`,`4`,other}; each maps to the exact message above.
- Indeterminate result: the LINK returns without a clean success or recognized fail-code ->
  "Sorry but the transfer could not be applied unable to determine success.". Reproduce via
  `STUB-XFRFUN`.
- Hard CICS failure: drives shared ABEND handler; not characterized.

## Nondeterminism & injection strategy
- `EXEC CICS ASKTIME` + `FORMATTIME` for screen date/time: fixed clock `2020-01-01 00:00:00 UTC`.
- `EIBTASKN`: fixed `0000001`. `APPLID`: fixed `CICSTEST`.
- The post-transfer balances returned by XFRFUN are real-world state; stubbed with fixed values
  via `STUB-XFRFUN`.
- `EIBAID`: controlled test input. No `FUNCTION RANDOM`, no `EXEC CICS DELAY`.

# BNK1DAC

## Purpose
BNK1DAC is the Display/Delete-Account presentation program. It displays the BMS map (`BNK1DA`
in mapset `BNK1DAM`), receives an account number, validates it, and issues
`EXEC CICS LINK PROGRAM('INQACC')` to retrieve the account for display. If the operator then
presses PF5, it issues `EXEC CICS LINK PROGRAM('DELACC')` to delete the displayed account and
reports the outcome.

## Role
presentation (BMS)

## Transaction ID
ODAC (verified from source + inventory). Linked business-logic programs: `INQACC` (inquiry) and
`DELACC` (delete).

## COMMAREA contract
- Copybooks: `src/base/cobol_copy/INQACC.cpy` (inquiry) and `src/base/cobol_copy/DELACC.cpy`
  (delete). Data seam = BMS map `BNK1DA` + these COMMAREAs.
- Inputs (screen): `ACCNOI` PIC X — account number; required, numeric. `EIBAID` selects the
  operation (ENTER = inquire, PF5 = delete).
- COMMAREA sent (golden `INQACC-COMMAREA-SENT` / `DELACC-COMMAREA-SENT`): account number +
  eyecatcher per target.
- Outputs (screen): `MESSAGEO`; on a successful inquiry the account detail fields and the prompt
  "If you wish to delete the Account press <PF5>."
- Status fields: INQACC found/`SUCCESS`; DELACC `COMM-SUCCESS` PIC X, `COMM-FAIL-CODE` PIC X.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none direct) | — | — | INQACC reads ACCOUNT (Db2); DELACC deletes ACCOUNT + writes PROCTRAN (Db2). Both stubbed here. |

## Branch / decision map
| Case id | Trigger | Observable result |
|---|---|---|
| `inquiry_happy_path` | Valid account + ENTER; INQACC found | Account details + "If you wish to delete the Account press <PF5>." LINK INQACC. |
| `inquiry_account_not_found` | INQACC not found | "Sorry, but that account number was not found." |
| `validation_blank_account` | `ACCNOI` blank | Account-required error; no LINK. |
| `validation_non_numeric_account` | `ACCNOI` non-numeric | Account-numeric error; no LINK. |
| `delete_happy_path` | PF5 after inquiry; DELACC `SUCCESS='Y'` | "Account <ACCNO> was successfully deleted." LINK DELACC. |
| `delete_fail_code_1` | DELACC `SUCCESS='N'`, `FAIL-CODE='1'` | "Sorry, but that account number was not found. Account NOT deleted." |
| `delete_fail_code_2` | `FAIL-CODE='2'` | "Sorry, but a datastore error occurred. Account NOT deleted." |
| `delete_fail_code_3` | `FAIL-CODE='3'` | "Sorry, but a delete error occurred. Account NOT deleted." |
| `delete_fail_other` | `FAIL-CODE` any other value | "Sorry, but a delete error occurred. Account NOT deleted." |
| `pf3_return_menu` | `EIBAID = DFHPF3` | Returns to main menu; no LINK. |
| `invalid_key` | any unhandled AID | "Invalid key pressed."; no LINK. |

## Failure modes
- Local validation: blank/non-numeric `ACCNOI` -> error message, no LINK.
- Inquiry not-found: INQACC signals not found -> "Sorry, but that account number was not found.".
- Delete collaborator failure: DELACC returns `COMM-SUCCESS='N'` with `COMM-FAIL-CODE` in
  {`1`,`2`,`3`,other}; each maps to the exact message above. Reproduce via `STUB-INQACC` /
  `STUB-DELACC`.
- Hard CICS failure: drives shared ABEND handler; not characterized.

## Nondeterminism & injection strategy
- `EXEC CICS ASKTIME` + `FORMATTIME` for screen date/time: fixed clock `2020-01-01 00:00:00 UTC`.
- `EIBTASKN`: fixed `0000001`. `APPLID`: fixed `CICSTEST`.
- The account detail returned by INQACC is real-world state; stubbed with fixed values via
  `STUB-INQACC`. The delete outcome is stubbed via `STUB-DELACC`.
- `EIBAID`: controlled test input (ENTER vs PF5 vs PF3 selects the branch). No `FUNCTION RANDOM`,
  no `EXEC CICS DELAY`.

# BNK1UAC

## Purpose
BNK1UAC is the Update-Account presentation program. It displays the BMS map (`BNK1UA` in
mapset `BNK1UAM`), receives an account number, validates it, and issues
`EXEC CICS LINK PROGRAM('INQACC')` to retrieve the account for display/amend. The operator then
amends the unlocked fields and presses PF5 to apply, which issues
`EXEC CICS LINK PROGRAM('UPDACC')`. It formats the result message back onto the screen.

## Role
presentation (BMS)

## Transaction ID
OUAC (verified from source + inventory). Linked business-logic programs: `INQACC` (inquiry) and
`UPDACC` (update).

## COMMAREA contract
- Copybooks: `src/base/cobol_copy/INQACC.cpy` (inquiry) and `src/base/cobol_copy/UPDACC.cpy`
  (update). Data seam = BMS map `BNK1UA` + these COMMAREAs.
- Inputs (screen): `ACCNOI` account number (required, numeric, used for inquiry). On update:
  `ACCTYPI` (CURRENT/SAVING/LOAN/MORTGAGE/ISA), `INTRTI` interest rate (numeric, >=0, <=9999.99,
  required for LOAN/MORTGAGE), `OVERDRI` overdraft (numeric), last/next statement dates (numeric +
  valid calendar dates). `EIBAID` selects the operation (ENTER = inquire, PF5 = apply update).
- COMMAREA sent (golden `INQACC-COMMAREA-SENT` / `UPDACC-COMMAREA-SENT`): account key (+ amended
  fields for update) + eyecatcher.
- Outputs (screen): `MESSAGEO`; on a successful inquiry the account detail + prompt
  "Please amend fields and hit <pf5> to apply changes".
- Status fields: INQACC found/`SUCCESS`; UPDACC `COMM-SUCCESS` PIC X.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none direct) | — | — | INQACC reads ACCOUNT (Db2); UPDACC reads/updates ACCOUNT (Db2). Both stubbed here. |

## Branch / decision map
| Case id | Trigger | Observable result |
|---|---|---|
| `inquiry_happy_path` | Valid account + ENTER; INQACC found | Account details + "Please amend fields and hit <pf5> to apply changes". LINK INQACC. |
| `inquiry_account_not_found` | INQACC not found (type spaces + last-stmt 0) | "This account number could not be found". |
| `validation_non_numeric_account` | `ACCNOI` non-numeric | Account-numeric error; no LINK. |
| `update_happy_path` | Amended valid fields + PF5; UPDACC `SUCCESS='Y'` | "Account update successfully applied." LINK UPDACC. |
| `update_invalid_acctype` | Amended `ACCTYPI` not in allowed set | Account-type error; no LINK. |
| `update_intrate_non_numeric` | `INTRTI` non-numeric | Interest-rate numeric error; no LINK. |
| `update_intrate_negative` | `INTRTI` < 0 | Interest-rate range error; no LINK. |
| `update_intrate_too_large` | `INTRTI` > 9999.99 | Interest-rate range error; no LINK. |
| `update_loan_zero_interest` | LOAN/MORTGAGE with zero/blank interest | Interest-required error; no LINK. |
| `update_overdraft_non_numeric` | `OVERDRI` non-numeric | Overdraft error; no LINK. |
| `update_last_stmt_non_numeric` | last-statement date non-numeric | Date-numeric error; no LINK. |
| `update_last_stmt_bad_date` | last-statement not a valid calendar date | Invalid-date error; no LINK. |
| `update_next_stmt_non_numeric` | next-statement date non-numeric | Date-numeric error; no LINK. |
| `update_next_stmt_bad_date` | next-statement not a valid calendar date | Invalid-date error; no LINK. |
| `update_link_failure` | UPDACC `SUCCESS='N'` | "Update unsuccessful, try again later." |
| `pf3_return_menu` | `EIBAID = DFHPF3` | Returns to main menu; no LINK. |
| `invalid_key` | any unhandled AID | "Invalid key pressed."; no LINK. |

## Failure modes
- Local validation: non-numeric `ACCNOI`; on update, invalid account type, malformed interest
  rate, missing interest for LOAN/MORTGAGE, non-numeric overdraft, or invalid statement dates ->
  error message, no LINK. Reproduce per fixture field value.
- Inquiry not-found: INQACC returns an empty account (type spaces + last-statement 0) ->
  "This account number could not be found".
- Update collaborator failure: UPDACC returns `COMM-SUCCESS='N'` -> "Update unsuccessful, try
  again later.". Reproduce via `STUB-INQACC` / `STUB-UPDACC`.
- Hard CICS failure: drives shared ABEND handler; not characterized.

## Nondeterminism & injection strategy
- `EXEC CICS ASKTIME` + `FORMATTIME` for screen date/time: fixed clock `2020-01-01 00:00:00 UTC`.
- `EIBTASKN`: fixed `0000001`. `APPLID`: fixed `CICSTEST`.
- The account detail returned by INQACC and the update outcome are real-world state; stubbed with
  fixed values via `STUB-INQACC` / `STUB-UPDACC`.
- `EIBAID`: controlled test input (ENTER vs PF5 vs PF3 selects the branch). No `FUNCTION RANDOM`,
  no `EXEC CICS DELAY`.

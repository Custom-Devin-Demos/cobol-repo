# BNK1DCS

## Purpose
BNK1DCS is the Display/Delete/Amend-Customer presentation program. It displays the BMS map
(`BNK1DC` in mapset `BNK1DCM`), receives a customer number, validates it, and issues
`EXEC CICS LINK PROGRAM('INQCUST')` to retrieve the customer for display. From the displayed
record the operator may press PF5 to delete (LINK `DELCUS`) or PF10 to update (LINK `UPDCUST`
after amending the unlocked fields).

## Role
presentation (BMS)

## Transaction ID
ODCS (verified from source + inventory). Linked business-logic programs: `INQCUST` (inquiry),
`DELCUS` (delete), `UPDCUST` (update).

## COMMAREA contract
- Copybooks: `src/base/cobol_copy/INQCUST.cpy`, `DELCUS.cpy`, `UPDCUST.cpy`. Data seam = BMS map
  `BNK1DC` + these COMMAREAs.
- Inputs (screen): `CUSTNOI` PIC X — customer number; required, numeric. On update: title, name,
  address fields (unlocked after PF10). `EIBAID` selects the operation (ENTER = inquire,
  PF5 = delete, PF10 = unlock/update).
- COMMAREA sent (golden `INQCUST-COMMAREA-SENT` / `DELCUS-COMMAREA-SENT` /
  `UPDCUST-COMMAREA-SENT`): customer key (+ amended fields for update) + eyecatcher.
- Outputs (screen): `MESSAGEO`; on a successful inquiry the customer detail + prompt
  "Customer lookup successful. <PF5> to Delete. <PF10> to Update."
- Status fields: INQCUST found/`SUCCESS`; DELCUS `COMM-SUCCESS`/`COMM-FAIL-CODE`;
  UPDCUST `COMM-SUCCESS`/`COMM-FAIL-CODE`.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none direct) | — | — | INQCUST reads CUSTOMER (VSAM); DELCUS reads CUSTOMER + cascades DELACC + writes PROCTRAN; UPDCUST rewrites CUSTOMER (VSAM). All stubbed here. |

## Branch / decision map
| Case id | Trigger | Observable result |
|---|---|---|
| `inquiry_happy_path` | Valid customer + ENTER; INQCUST found | Customer details + "Customer lookup successful. <PF5> to Delete. <PF10> to Update." LINK INQCUST. |
| `customer_not_found` | INQCUST not found | "Sorry, but that customer number was not found." |
| `validation_blank_customer` | `CUSTNOI` blank | Customer-required error; no LINK. |
| `validation_non_numeric_customer` | `CUSTNOI` non-numeric | Customer-numeric error; no LINK. |
| `delete_happy_path` | PF5; DELCUS `SUCCESS='Y'` | "Customer <CUSTNO> and associated accounts were successfully deleted." LINK DELCUS. |
| `delete_fail_code_1` | DELCUS `SUCCESS='N'`, `FAIL-CODE='1'` | "Sorry but that Cust no was not found. Customer NOT deleted." |
| `delete_fail_code_2` | `FAIL-CODE='2'` | "Sorry but a datastore error occurred. Action NOT applied." |
| `delete_fail_code_3` | `FAIL-CODE='3'` | "Sorry but a delete error occurred. Customer NOT deleted." |
| `delete_fail_other` | `FAIL-CODE` any other value | "Sorry but an error occurred. Customer NOT deleted." |
| `update_unlock_pf10` | PF10 after inquiry | Fields unlocked; "Amend data then press <ENTER>." No LINK yet. |
| `update_happy_path` | Amended + ENTER; UPDCUST `SUCCESS='Y'` | "Customer <CUSTNO> was updated successfully". LINK UPDCUST. |
| `update_invalid_title` | Amended title not in valid list | Title-invalid error; no LINK. |
| `update_address_all_spaces` | Amended address all spaces | Address-required error; no LINK. |
| `update_fail_code_1` | UPDCUST `SUCCESS='N'`, `FAIL-CODE='1'` | "Sorry but that Cust no was not found. Customer NOT updated." |
| `update_fail_code_2` | `FAIL-CODE='2'` | "Sorry but a datastore error occurred. Customer NOT updated." |
| `update_fail_code_3` | `FAIL-CODE='3'` | "Sorry but an update error occurred. Customer NOT updated." |
| `update_fail_other` | `FAIL-CODE` any other value | "Sorry but an unknown error occurred. Customer NOT updated." |
| `pf3_return_menu` | `EIBAID = DFHPF3` | Returns to main menu; no LINK. |
| `invalid_key` | any unhandled AID | "Invalid key pressed."; no LINK. |

## Failure modes
- Local validation: blank/non-numeric `CUSTNOI`; on update, invalid title or blank address ->
  error message, no LINK.
- Inquiry not-found: INQCUST signals not found -> "Sorry, but that customer number was not found.".
- Delete collaborator failure: DELCUS `COMM-SUCCESS='N'`, `COMM-FAIL-CODE` in {`1`,`2`,`3`,other}.
- Update collaborator failure: UPDCUST `COMM-SUCCESS='N'`, `COMM-FAIL-CODE` in {`1`,`2`,`3`,other}.
  Reproduce via `STUB-INQCUST` / `STUB-DELCUS` / `STUB-UPDCUST`.
- Hard CICS failure: drives shared ABEND handler; not characterized.

## Nondeterminism & injection strategy
- `EXEC CICS ASKTIME` + `FORMATTIME` for screen date/time: fixed clock `2020-01-01 00:00:00 UTC`.
- `EIBTASKN`: fixed `0000001`. `APPLID`: fixed `CICSTEST`.
- The customer detail returned by INQCUST and the delete/update outcomes are real-world state;
  stubbed with fixed values via `STUB-INQCUST` / `STUB-DELCUS` / `STUB-UPDCUST`.
- `EIBAID`: controlled test input (ENTER / PF5 / PF10 / PF3 select the branch). No `FUNCTION
  RANDOM`, no `EXEC CICS DELAY`.

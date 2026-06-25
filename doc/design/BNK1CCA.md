# BNK1CCA

## Purpose
BNK1CCA is the list-accounts-for-a-customer presentation program. It displays the BMS map
(`BNK1CC` in mapset `BNK1CCM`), receives a customer number, validates it, then issues
`EXEC CICS LINK PROGRAM('INQACCCU')` to retrieve all accounts for that customer. It formats the
returned account array (up to the screen's row capacity) and a summary message onto the screen.

## Role
presentation (BMS)

## Transaction ID
OCCA (verified from source + inventory). Linked business-logic program: `INQACCCU`.

## COMMAREA contract
- Copybook: `src/base/cobol_copy/INQACCCU.cpy` (LINK target COMMAREA). Data seam = BMS map
  `BNK1CC` + this COMMAREA.
- Inputs (screen -> COMMAREA): `CUSTNOI` PIC X(10) — customer number; must be numeric.
- COMMAREA sent (golden `INQACCCU-COMMAREA-SENT`): `INQACCCU-CUSTOMER-NO`,
  `INQACCCU-EYECATCHER`.
- Outputs (screen): `MESSAGEO` summary line; the per-row account fields (account number, type,
  balance) for each returned account.
- Status fields returned by INQACCCU: `INQACCCU-SUCCESS` PIC X ('Y'/'N'),
  `CUSTOMER-FOUND` PIC X ('Y'/'N'), `ACCOUNT-COUNT` numeric.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none direct) | — | — | INQACCCU (LINK target) reads ACCOUNT (Db2 cursor, all accounts for a customer). Stubbed here. |

## Branch / decision map
| Case id | Trigger | Observable result |
|---|---|---|
| `happy_path` | Valid customer; `SUCCESS='Y'`, `ACCOUNT-COUNT>0` | "<COUNT> accounts found" + account rows. LINK issued. |
| `invalid_customer_non_numeric` | `CUSTNOI` non-numeric | "Please enter a customer number."; no LINK. |
| `customer_not_found` | `CUSTOMER-FOUND='N'` | "Unable to find customer <CUSTNO>". |
| `no_accounts` | `SUCCESS='Y'`, `ACCOUNT-COUNT=0` | "No accounts found for customer". |
| `error_accessing_accounts` | `SUCCESS='N'` | "Error accessing accounts for customer <CUSTNO>." |
| `boundary_max_accounts` | `ACCOUNT-COUNT` = screen max (e.g. 20) | All display rows filled; "<COUNT> accounts found". |
| `pf3_return_menu` | `EIBAID = DFHPF3` | Returns to main menu; no LINK. |
| `invalid_key` | any unhandled AID | "Invalid key pressed."; no LINK. |

## Failure modes
- Local validation: non-numeric `CUSTNOI` -> "Please enter a customer number.", no LINK.
- Collaborator-signalled not-found: `CUSTOMER-FOUND='N'` -> "Unable to find customer <CUSTNO>".
- Collaborator error: `INQACCCU-SUCCESS='N'` -> "Error accessing accounts for customer <CUSTNO>.".
- Empty result set: `SUCCESS='Y'` but `ACCOUNT-COUNT=0` -> "No accounts found for customer".
  Reproduce each by stubbing `STUB-INQACCCU` with the relevant status fields.

## Nondeterminism & injection strategy
- `EXEC CICS ASKTIME` + `FORMATTIME` for screen date/time: fixed clock `2020-01-01 00:00:00 UTC`.
- `EIBTASKN`: fixed `0000001`. `APPLID`: fixed `CICSTEST`.
- The account array returned by INQACCCU is real-world state; stubbed with fixed account rows and
  counts via `STUB-INQACCCU` in the fixture.
- `EIBAID`: controlled test input. No `FUNCTION RANDOM`, no `EXEC CICS DELAY`.

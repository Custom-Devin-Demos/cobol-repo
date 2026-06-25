# BNK1CCS

## Purpose
BNK1CCS is the Create-Customer presentation program. It displays the BMS map (`BNK1CS` in
mapset `BNK1CSM`), receives the customer's title, name, address and date of birth, validates
every field locally, then issues `EXEC CICS LINK PROGRAM('CRECUST')` to create the customer
record. It formats the created customer number / result message back onto the screen.

## Role
presentation (BMS)

## Transaction ID
OCCS (verified from source + inventory). Linked business-logic program: `CRECUST`.

## COMMAREA contract
- Copybook: `src/base/cobol_copy/CRECUST.cpy` (LINK target COMMAREA). Data seam = BMS map
  `BNK1CS` + this COMMAREA.
- Inputs (screen -> validated -> COMMAREA): `TITLEI` (one of Mr, Mrs, Miss, Ms, Dr, Drs,
  Professor, Lord, Sir, Lady), `FNAMEI` (first name, required), `SNAMEI` (surname, required),
  `ADDR1I` (address line 1, required), DOB fields `DOBDDI`/`DOBMMI`/`DOBYYYYI` (each required,
  numeric, in range).
- COMMAREA sent (golden `CRECUST-COMMAREA-SENT`): customer name/title/address/DOB fields +
  `COMM-EYECATCHER`.
- Outputs (screen): `MESSAGEO`; on success the created customer number.
- Status fields returned by CRECUST: `COMM-SUCCESS` PIC X ('Y'/'N'),
  `COMM-FAIL-CODE` PIC X (see Failure modes).

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none direct) | — | — | CRECUST (LINK target) writes CUSTOMER (VSAM) + PROCTRAN (Db2), runs an async CRDTAGY credit check and uses a named counter. All stubbed here. |

## Branch / decision map
| Case id | Trigger | Observable result |
|---|---|---|
| `happy_path` | All fields valid; `SUCCESS='Y'` | "The Customer record has been successfully created" + customer number. LINK issued. |
| `title_blank` | `TITLEI` blank | Title-required / invalid-title error; no LINK. |
| `title_invalid` | `TITLEI` not in valid list | "Valid titles are: Mr,Mrs,Miss,Ms,Dr,Drs,Professor,Lord,Sir,Lady"; no LINK. |
| `first_name_blank` | `FNAMEI` blank | First-name required error; no LINK. |
| `surname_blank` | `SNAMEI` blank | Surname required error; no LINK. |
| `address1_blank` | `ADDR1I` blank | Address required error; no LINK. |
| `dob_dd_blank` | `DOBDDI` blank | DOB day required error; no LINK. |
| `dob_dd_non_numeric` | `DOBDDI` non-numeric | DOB day numeric error; no LINK. |
| `dob_dd_out_of_range` | `DOBDDI` out of 1–31 | DOB day range error; no LINK. |
| `dob_mm_blank` | `DOBMMI` blank | DOB month required error; no LINK. |
| `dob_mm_non_numeric` | `DOBMMI` non-numeric | DOB month numeric error; no LINK. |
| `dob_mm_out_of_range` | `DOBMMI` out of 1–12 | DOB month range error; no LINK. |
| `dob_yyyy_blank` | `DOBYYYYI` blank | DOB year required error; no LINK. |
| `dob_yyyy_non_numeric` | `DOBYYYYI` non-numeric | DOB year numeric error; no LINK. |
| `fail_code_o` | CRECUST `SUCCESS='N'`, `FAIL-CODE='O'` | "Sorry, customer is too old. Please check D.O.B." |
| `fail_code_y` | `FAIL-CODE='Y'` | "Sorry, customer D.O.B. is in the future." |
| `fail_code_z` | `FAIL-CODE='Z'` | "Sorry, customer D.O.B. is invalid." |
| `fail_generic` | `FAIL-CODE` any other value | "Sorry but unable to create Customer record " |
| `screen_not_cleared` | re-entry with stale map data | Map re-validated; documents the non-first-entry path. |
| `pf3_return_menu` | `EIBAID = DFHPF3` | Returns to main menu; no LINK. |
| `invalid_key` | any unhandled AID | "Invalid key pressed."; no LINK. |

## Failure modes
- Local validation: invalid title, blank name/surname/address, or malformed DOB component sets a
  field-specific message and suppresses the LINK. Reproduce per fixture field value.
- Collaborator failure: CRECUST returns `COMM-SUCCESS='N'` with `COMM-FAIL-CODE` in
  {`O`,`Y`,`Z`,generic}; each maps to the exact message above. Reproduce via `STUB-CRECUST`.
- Hard CICS failure: drives shared ABEND handler; not characterized.

## Nondeterminism & injection strategy
- `EXEC CICS ASKTIME` + `FORMATTIME` for screen date/time: fixed clock `2020-01-01 00:00:00 UTC`.
- `EIBTASKN`: fixed `0000001`. `APPLID`: fixed `CICSTEST`.
- The created customer number (driven by CRECUST's named counter + async credit check) is
  nondeterministic; stubbed with a fixed value via `STUB-CRECUST`. The CRDTAGY credit score is
  fixed at 500 per the conventions.
- `EIBAID`: controlled test input. No `FUNCTION RANDOM` in this presentation program; the async
  3-second wait belongs to CRECUST, not BNK1CCS.

# BNKMENU

## Purpose
BNKMENU is the main-menu presentation program for the CBSA banking application. It displays
the bank's action menu (BMS map `BNK1ME` in mapset `BNK1MAI`), reads the single-character
action the operator types, validates it, and dispatches to the relevant business screen by
issuing a pseudo-conversational `EXEC CICS RETURN TRANSID(...)` for the chosen transaction.
It performs no business logic and links to no business-logic program itself.

## Role
presentation (BMS)

## Transaction ID
OMEN (the program re-drives itself with `RETURN TRANSID('OMEN')` on the initial display, then
hands off to the selected transaction). Dispatch targets, verified from source:
`'1' -> ODCS`, `'2' -> ODAC`, `'3' -> OCCS`, `'4' -> OCAC`, `'5' -> OUAC`, `'6' -> OCRA`,
`'7' -> OTFN`, `'A' -> OCCA`. Note: the inventory lists the dispatch loosely as "XCTL"; the
actual mechanism in source is `EXEC CICS RETURN TRANSID(...)` (pseudo-conversational), not XCTL.

## COMMAREA contract
- Copybook: none (no business-logic LINK). The data seam is the BMS map `BNK1ME` plus the
  CICS terminal control fields `EIBAID` (which key was pressed), `EIBCALEN` (first-entry
  detection) and the outbound `RETURN TRANSID`.
- Inputs (screen / EIB):
  - `ACTIONI` PIC X(1) — the menu option typed by the operator.
  - `EIBAID` — attention id (ENTER, PF3, PF12, CLEAR, PA1/PA2/PA3, other).
  - `EIBCALEN` — zero on first entry (cold start), non-zero on re-entry.
- Outputs (screen):
  - `MESSAGEO` PIC X(79) — error/info line (e.g. validation error or termination message).
  - `ACTIONO` / `ACTION-ALPHA` — echoed action.
  - Outbound transaction: the `RETURN TRANSID` value (recorded in the golden as
    `RETURN-TRANSID`).
- Status/return fields: none (no COMM-SUCCESS / COMM-FAIL-CODE; success is "the right next
  transaction was selected and no error message shown").

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none) | — | — | BNKMENU touches no VSAM file or Db2 table directly. On a CICS RECEIVE/SEND failure it writes an ABEND record via the shared ABNDPROC handler (ABNDFILE), which is out of scope for menu characterization. |

## Branch / decision map
| Case id | Trigger | Observable result |
|---|---|---|
| `first_entry` | `EIBCALEN = 0` | Menu map sent erased (empty), cursor on ACTION, `RETURN TRANSID('OMEN')`. No dispatch. |
| `option_1_display_customer` | `ACTIONI='1'`, ENTER | `RETURN TRANSID('ODCS')`. |
| `option_2_display_account` | `ACTIONI='2'`, ENTER | `RETURN TRANSID('ODAC')`. |
| `option_3_create_customer` | `ACTIONI='3'`, ENTER | `RETURN TRANSID('OCCS')`. |
| `option_4_create_account` | `ACTIONI='4'`, ENTER | `RETURN TRANSID('OCAC')`. |
| `option_5_update_account` | `ACTIONI='5'`, ENTER | `RETURN TRANSID('OUAC')`. |
| `option_6_credit_debit` | `ACTIONI='6'`, ENTER | `RETURN TRANSID('OCRA')`. |
| `option_7_transfer` | `ACTIONI='7'`, ENTER | `RETURN TRANSID('OTFN')`. |
| `option_a_list_accounts` | `ACTIONI='A'`, ENTER | `RETURN TRANSID('OCCA')`. |
| `invalid_option` | `ACTIONI` not in {1..7, A}, ENTER | `MESSAGEO = 'You must enter a valid value (1-7 or A).'`, map re-sent, no dispatch. |
| `pf3_exit` | `EIBAID = DFHPF3` (combined with PF12 in one source branch) | `SEND TEXT 'Session Ended'` erased, `EXEC CICS RETURN` (session ends). |
| `pf12_exit` | `EIBAID = DFHPF12` (combined with PF3 in one source branch) | `SEND TEXT 'Session Ended'` erased, `EXEC CICS RETURN` (session ends). |
| `clear_key` | `EIBAID = DFHCLEAR` | Screen erased + keyboard freed, `EXEC CICS RETURN`. No dispatch. |
| `invalid_key` | any other AID (and not PA1/PA2/PA3) | `MESSAGEO = 'Invalid key pressed.'`, map re-sent, no dispatch. |

(`PA1/PA2/PA3` simply `CONTINUE` and fall through; they do not materially change output and
are not given a separate fixture.)

## Failure modes
- Input-validation failure (`invalid_option`): a non-blank, out-of-range action produces the
  fixed validation message and re-displays the menu; no transaction is dispatched.
- Wrong-key failure (`invalid_key`): any AID other than ENTER / PF3 / PF12 / CLEAR / PA1-3
  produces `'Invalid key pressed.'`.
- Hard failure: a non-`NORMAL` RESP on SEND/RECEIVE MAP or on the RETURN drives the standard
  ABEND path (`ABEND-THIS-TASK` -> ABCODE `HBNK` via the shared abend handler). Not
  characterized here (requires forcing a CICS RESP error).

## Nondeterminism & injection strategy
- `EXEC CICS ASKTIME` + `FORMATTIME` (used to build the date/time placed on ABEND records and
  potentially the screen header): neutralized with the standard fixed clock
  `2020-01-01 00:00:00 UTC` (abstime `0`).
- `EIBTASKN` (task number, copied into ABEND records): fixed to `0000001`.
- `EIBAID` / `EIBCALEN`: not nondeterministic — they are the controlled test inputs (set per
  fixture).
- `APPLID`: fixed literal `CICSTEST` per the conventions.
- No `FUNCTION RANDOM`, no named counters, no `EXEC CICS DELAY` in this program.

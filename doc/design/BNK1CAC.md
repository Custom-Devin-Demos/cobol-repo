# BNK1CAC

## Purpose
BNK1CAC is the Create-Account presentation program. It displays the create-account BMS map
(`BNK1CA` in mapset `BNK1CAM`), receives the operator's input (customer number, account type,
interest rate, overdraft limit), validates every field locally, and on success issues
`EXEC CICS LINK PROGRAM('CREACC')` passing the CREACC COMMAREA. It then formats the linked
program's result (the created account's sort code, number, opening/statement dates, balances)
back onto the screen, or shows the relevant error message.

## Role
presentation (BMS)

## Transaction ID
OCAC (verified from source RETURN TRANSID and `doc/CBSA_Program_Inventory.md`). Linked
business-logic program: `CREACC` via `EXEC CICS LINK`.

## COMMAREA contract
- Copybook: `src/base/cobol_copy/CREACC.cpy` (the LINK target's COMMAREA). The data seam is the
  BMS map `BNK1CA` plus this COMMAREA.
- Inputs (screen -> validated -> COMMAREA to CREACC):
  - `CUSTNOI` PIC X(10) — customer number; must be 10 numeric digits.
  - `ACCTYPI` PIC X(8) — account type; one of ISA / CURRENT / LOAN / SAVING / MORTGAGE
    (case-insensitive, upper-cased before sending).
  - `INTRTI` PIC X(7) — interest rate; numeric, 0–2 decimal places, range 0–9999.99.
  - `OVERDRI` PIC X(10) — overdraft limit; non-negative integer.
- COMMAREA sent (captured in golden as `CREACC-COMMAREA-SENT`): `SUBPGM-CUSTOMER-NO`,
  `SUBPGM-ACC-TYPE`, `SUBPGM-INTEREST-RATE`, `SUBPGM-OVERDRAFT-LIMIT`, `SUBPGM-EYECATCHER`.
- Outputs (screen): `MESSAGEO` PIC X(n) message line; on success `SRTCDO`, `ACCNOO`,
  `OPENDDO`/`OPENMMO`/`OPENYYO` (opened date split), `AVAILO`, `ACTBALO` (formatted balances).
- Status fields returned by CREACC: `SUBPGM-SUCCESS` PIC X ('Y'/'N'),
  `SUBPGM-FAIL-CODE` PIC X (see Failure modes).

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none direct) | — | — | BNK1CAC touches no VSAM/Db2 directly. CREACC (the LINK target) reads/updates CONTROL and writes ACCOUNT + PROCTRAN in Db2; those mutations are the collaborator's responsibility and are stubbed here, not characterized. |

## Branch / decision map
| Case id | Trigger | Observable result |
|---|---|---|
| `happy_path` | All fields valid; CREACC returns `SUCCESS='Y'` | Success message + created account details on screen; LINK issued. |
| `custno_blank` | `CUSTNOI` blank | "Please enter a customer number." (or field-specific prompt); no LINK. |
| `custno_non_numeric` | `CUSTNOI` non-numeric | Numeric-validation error; no LINK. |
| `acctype_blank` | `ACCTYPI` blank | Account-type required error; no LINK. |
| `acctype_invalid` | `ACCTYPI` not in allowed set | Account-type invalid error; no LINK. |
| `intrate_blank` | `INTRTI` blank | Interest-rate required error; no LINK. |
| `intrate_non_numeric` | `INTRTI` non-numeric | Interest-rate numeric error; no LINK. |
| `intrate_two_points` | `INTRTI` has two decimal points | Interest-rate format error; no LINK. |
| `intrate_too_many_decimals` | `INTRTI` >2 decimals | Interest-rate format error; no LINK. |
| `intrate_negative` | `INTRTI` negative | Interest-rate range error; no LINK. |
| `intrate_too_large` | `INTRTI` >9999.99 | Interest-rate range error; no LINK. |
| `overdraft_not_positive_int` | `OVERDRI` not a non-negative integer | Overdraft error; no LINK. |
| `fail_code_1` | CREACC `SUCCESS='N'`, `FAIL-CODE='1'` | "The supplied customer number does not exist." |
| `fail_code_2` | `FAIL-CODE='2'` | "The customer data cannot be accessed, unable to create account." |
| `fail_code_3` | `FAIL-CODE='3'` | "Account record creation failed. (unable to ENQ ACCOUNT NC)." |
| `fail_code_4` | `FAIL-CODE='4'` | "Account record creation failed, (unable to increment ACCOUNT NC)." |
| `fail_code_5` | `FAIL-CODE='5'` | "Account record creation failed, (unable to restore ACCOUNT NC)." |
| `fail_code_6` | `FAIL-CODE='6'` | "Account record creation failed, (unable to WRITE to ACCOUNT file)." |
| `fail_code_7` | `FAIL-CODE='7'` | "Account record creation failed, (unable to INSERT into ACCOUNT)." |
| `fail_code_8` | `FAIL-CODE='8'` | "Account record creation failed, (too many accounts)." |
| `fail_code_9` | `FAIL-CODE='9'` | "Account record creation failed, unable to count accounts." |
| `fail_code_a` | `FAIL-CODE='A'` | "Account record creation failed, account type unsupported." |
| `fail_code_other` | `FAIL-CODE` any other value | "The account was not created." |
| `pf3_return_menu` | `EIBAID = DFHPF3` | Returns to main menu (RETURN TRANSID OMEN); no LINK. |
| `invalid_key` | any unhandled AID | "Invalid key pressed."; no LINK. |

## Failure modes
- Local input validation: any invalid field sets the screen message and suppresses the LINK
  (no datastore mutation). Reproduce by supplying the offending field value per fixture.
- Collaborator failure: CREACC returns `SUBPGM-SUCCESS='N'` with `SUBPGM-FAIL-CODE` in
  {`1`..`9`,`A`,other}; BNK1CAC maps each code to the exact message above. Reproduce by stubbing
  `STUB-CREACC` with the desired `SUBPGM-SUCCESS`/`SUBPGM-FAIL-CODE` in the fixture.
- Hard CICS failure (non-NORMAL RESP on MAP I/O or LINK): drives the shared ABEND handler; not
  characterized.

## Nondeterminism & injection strategy
- `EXEC CICS ASKTIME` + `FORMATTIME` for the screen date/time header: neutralized with the fixed
  clock `2020-01-01 00:00:00 UTC` (abstime `0`).
- `EIBTASKN` (task number on ABEND records): fixed `0000001`.
- `APPLID`: fixed literal `CICSTEST`.
- The CREACC response (sort code, account number, opened/statement dates, balances) is
  nondeterministic real-world state; it is **stubbed** with fixed values via `STUB-CREACC` in the
  fixture (e.g. sort code `987654`, number `00000123`, opened `01012020`).
- `EIBAID`: controlled test input (set per fixture), not nondeterministic.
- No `FUNCTION RANDOM` and no `EXEC CICS DELAY` in this program.

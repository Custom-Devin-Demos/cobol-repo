# GETCOMPY

## Purpose
Returns the application's hard-coded company name to its caller. It moves the literal
`'CICS Bank Sample Application'` into the COMMAREA and returns. It performs no I/O and has no
business logic beyond this one assignment.

## Role
utility

## Transaction ID
N/A — invoked via EXEC CICS LINK with COMMAREA. `BANK.csd` defines `PROGRAM(GETCOMPY)` but no
transaction maps to it; callers LINK to it to obtain the company name.

## COMMAREA contract
- Copybook: `src/base/cobol_copy/GETCOMPY.cpy`
- Inputs: none. The caller passes an (uninitialised) COMMAREA; no input field is read.
- Outputs:
  | Field | PIC | Meaning |
  |---|---|---|
  | `COMPANY-NAME` (under `GETCompanyOperation`) | `X(40)` | The company name, set to `'CICS Bank Sample Application'`. |
- Status/return fields: none. The program does not set a success/fail flag; it always
  succeeds and always returns the same value.

Note on the MOVE: the source literal `'CICS Bank Sample Application'` is 28 characters. Moving
it to the 40-byte alphanumeric `COMPANY-NAME` left-justifies and space-pads on the right, so
the returned value is the 28-character name followed by 12 trailing spaces.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none) | — | — | The program reads and writes no VSAM file or Db2 table. |

## Branch / decision map
| Branch id | Condition | Expected behaviour |
|---|---|---|
| `happy_path` | Always (no conditional logic) | `COMPANY-NAME` is set to `'CICS Bank Sample Application'` (space-padded to 40); `EXEC CICS RETURN`. |

There are no conditional branches, no fail codes, and no error paths in this program.

## Failure modes
None. The program has no `IF`/`EVALUATE`, no EXEC CICS calls that can fail (only
`EXEC CICS RETURN`), no SQL, no file I/O, and no `ABNDPROC`/`EXEC CICS ABEND` path. It cannot
signal failure through the COMMAREA.

## Nondeterminism & injection strategy
None. The program uses no `FUNCTION RANDOM`, no `CURRENT-DATE`, no `ASKTIME`/`FORMATTIME`, no
`EIBTASKN`-seeded logic, no `EXEC CICS DELAY`, and no named counters. Its output is a fixed
literal and is therefore already deterministic with no injection required. (For consistency
the fixture still records the standard fixed clock / seed / `EIBTASKN` values from
`SAFETY_NET_CONVENTIONS.md` §3, but none of them affect the output.)

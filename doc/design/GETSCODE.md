# GETSCODE

## Purpose
Returns the bank's branch sort code to its caller. It copies the single hard-coded
sort-code literal (`987654`, defined in `SORTCODE.cpy`) into the COMMAREA and returns. It
performs no I/O and has no business logic beyond this one assignment.

## Role
utility

## Transaction ID
N/A — invoked via EXEC CICS LINK with COMMAREA. `BANK.csd` defines `PROGRAM(GETSCODE)` but
no transaction maps to it; callers LINK to it to obtain the sort code.

## COMMAREA contract
- Copybook: `src/base/cobol_copy/GETSCODE.cpy`
- Inputs: none. The caller passes an (uninitialised) COMMAREA; no input field is read.
- Outputs:
  | Field | PIC | Meaning |
  |---|---|---|
  | `SORTCODE` (under `GETSORTCODEOperation`) | `X(6)` (copybook spells it `xXXXXX`) | The bank sort code, set to the literal `987654`. |
- Status/return fields: none. The program does not set a success/fail flag; it always
  succeeds and always returns the same value.

Note on the MOVE: `LITERAL-SORTCODE` is `PIC 9(6) VALUE 987654` (from `SORTCODE.cpy`, copied
in with `REPLACING ==SORTCODE== BY ==LITERAL-SORTCODE==`). Moving a 6-digit numeric to a
6-char alphanumeric yields the characters `"987654"`.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none) | — | — | The program reads and writes no VSAM file or Db2 table. |

## Branch / decision map
| Branch id | Condition | Expected behaviour |
|---|---|---|
| `happy_path` | Always (no conditional logic) | `SORTCODE` in the COMMAREA is set to `"987654"`; `EXEC CICS RETURN`. |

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

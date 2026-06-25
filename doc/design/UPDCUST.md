# UPDCUST

## Purpose
Updates the name and/or address of an existing CUSTOMER record. It validates that the
title embedded at the start of the supplied name is a recognised title, reads the
target CUSTOMER record under update lock, conditionally overwrites the name and/or
address (leaving other fields intact), rewrites the record, and echoes the resulting
record back in the COMMAREA. Date of birth, credit score and credit-score review date
are never modified by this program.

## Role
business-logic

## Transaction ID
N/A — invoked via EXEC CICS LINK with COMMAREA. (Driven from the BMS screen program
`BNK1UCS`, transaction `OUCS`; `BANK.csd` only defines `PROGRAM(UPDCUST)`.)

## COMMAREA contract
- Copybook: `src/base/cobol_copy/UPDCUST.cpy`
- Inputs (caller sets before invocation):
  - `COMM-CUSTNO` PIC X(10) — customer number key (the sort code used is the hard-coded
    `SORTCODE` literal `987654`; `COMM-SCODE` is overwritten by the program).
  - `COMM-NAME` PIC X(60) — new name; the first space-delimited token must be a valid
    title. All-spaces means "do not change the name".
  - `COMM-ADDR` PIC X(160) — new address. All-spaces means "do not change the address".
- Pass-through / unused-as-input: `COMM-DOB` PIC 9(8), `COMM-CREDIT-SCORE` PIC 9(3),
  `COMM-CS-REVIEW-DATE` PIC 9(8) — not used to update the record; on success they are
  overwritten with the values read from the existing record.
- Outputs (program sets on return, fully populated only when `COMM-UPD-SUCCESS='Y'`):
  - `COMM-EYE` PIC X(4), `COMM-SCODE` PIC X(6), `COMM-CUSTNO` PIC X(10),
    `COMM-NAME` PIC X(60), `COMM-ADDR` PIC X(160), `COMM-DOB` PIC 9(8),
    `COMM-CREDIT-SCORE` PIC 9(3), `COMM-CS-REVIEW-DATE` PIC 9(8) — echoed from the
    updated record.
- Status/return fields:
  - `COMM-UPD-SUCCESS` PIC X — `Y` success, `N` failure.
  - `COMM-UPD-FAIL-CD` PIC X — `T` invalid title, `1` customer not found, `2` other
    read error, `3` rewrite error, `4` both name and address empty/space.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|-----------|------|------------------------|-------|
| CUSTOMER  | VSAM | U (READ UPDATE + REWRITE) | Keyed read for update by sort code + customer number, then rewrite with the modified name/address. |

## Branch / decision map
| Branch id | Condition | Observable result |
|-----------|-----------|-------------------|
| `happy_path` | Valid title; both name and address supplied; READ + REWRITE succeed. | `UPD-SUCCESS='Y'`, `UPD-FAIL-CD=' '`, record's name and address changed. |
| `fail_code_T` | First token of `COMM-NAME` is not a recognised title. | `UPD-SUCCESS='N'`, `UPD-FAIL-CD='T'`, immediate GOBACK, no datastore access. |
| `fail_code_1` | Valid title but the customer key is absent (READ UPDATE → `NOTFND`). | `UPD-SUCCESS='N'`, `UPD-FAIL-CD='1'`. |
| `fail_code_2` | Valid title; READ UPDATE returns a non-`NORMAL`, non-`NOTFND` response. | `UPD-SUCCESS='N'`, `UPD-FAIL-CD='2'`. |
| `fail_code_3` | Valid title; READ UPDATE succeeds but REWRITE returns non-`NORMAL`. | `UPD-SUCCESS='N'`, `UPD-FAIL-CD='3'`, record unchanged on disk. |
| `fail_code_4` | Valid (blank) title; READ succeeds but both name and address are empty/space. | `UPD-SUCCESS='N'`, `UPD-FAIL-CD='4'`, no rewrite. |
| `update_address_only` | Valid (blank) title; name blank, address supplied. | `UPD-SUCCESS='Y'`, only the address rewritten. |
| `update_name_only` | Valid title; address blank, name supplied. | `UPD-SUCCESS='Y'`, only the name rewritten. |

## Failure modes
- **Fail code `T`:** the name is unstrung on the first space and the leading token is
  compared against the allowed titles (`Professor`, `Mr`, `Mrs`, `Miss`, `Ms`, `Dr`,
  `Drs`, `Lord`, `Sir`, `Lady`, or all-spaces). A non-match sets `UPD-FAIL-CD='T'` and
  GOBACKs before any datastore access. Reproduced with a name whose first token is not a
  title (e.g. `Xyz Nobody`).
- **Fail code `1`:** `READ FILE('CUSTOMER') ... UPDATE` returns `DFHRESP(NOTFND)`.
  Reproduced by targeting a key absent from the seeded CUSTOMER file.
- **Fail code `2`:** the same READ returns any other non-`NORMAL` response. Reproduced by
  injecting an `IOERR` (or similar) on the read.
- **Fail code `3`:** `REWRITE FILE('CUSTOMER')` returns non-`NORMAL`. Reproduced by
  injecting a fault on the rewrite after a successful read.
- **Fail code `4`:** after a successful read, both `COMM-NAME` and `COMM-ADDR` are
  empty/space, so the program refuses to blank out the record. Reproduced by supplying
  empty name and address.

## Nondeterminism & injection strategy
- **No `FUNCTION RANDOM`, no async work, no named counter.** The program's logic is a
  deterministic function of its COMMAREA input and the seeded CUSTOMER record.
- **`EXEC CICS DELAY` (SYSIDERR retry loops on the READ/REWRITE):** treated as a no-op
  (zero wait) by the harness; not exercised on the documented branches.
- **Clock / `APPLID` (abend path only):** fixed instant `2020-01-01 00:00:00`, abstime
  `0`, `APPLID` literal `CICSTEST`. Only reached if the program escalates to the abend
  handler; the documented branches return through the COMMAREA instead.

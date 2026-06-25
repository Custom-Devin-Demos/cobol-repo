# INQCUST

## Purpose
Given a customer number, INQCUST returns the full CUSTOMER record (eyecatcher, sort
code, number, name, address, date of birth, credit score and credit-score review date).
It supports three input modes via the incoming customer number: an explicit number
(direct keyed read), all-nines `9999999999` (return the highest/last customer in use),
and all-zeros `0000000000` (return a *random* existing customer). When the requested
customer does not exist it returns the supplied number with a blanked record and a
fail code; on unexpected datastore errors it abends through `ABNDPROC`.

## Role
business-logic

## Transaction ID
N/A — invoked via EXEC CICS LINK with COMMAREA. (Driven from the BMS screen program
`BNK1DCS`, transaction `ODCS`; INQCUST itself has no transaction id — `BANK.csd` only
defines `PROGRAM(INQCUST)`.)

## COMMAREA contract
- Copybook: `src/base/cobol_copy/INQCUST.cpy`
- Inputs (caller sets before invocation):
  - `INQCUST-CUSTNO` PIC 9(10) — customer number to look up; `0000000000` = random
    customer, `9999999999` = last (highest) customer in use, any other value = direct
    keyed read.
  - (`INQCUST-SCODE` PIC X(6) is overwritten by the program — the sort code used is
    always the hard-coded `SORTCODE` literal `987654` from `SORTCODE.cpy`.)
- Outputs (program sets on return, only fully populated when `INQCUST-INQ-SUCCESS='Y'`):
  - `INQCUST-EYE` PIC X(4) — `CUST`.
  - `INQCUST-SCODE` PIC X(6) — `987654`.
  - `INQCUST-CUSTNO` PIC 9(10) — resolved customer number.
  - `INQCUST-NAME` PIC X(60).
  - `INQCUST-ADDR` PIC X(160).
  - `INQCUST-DOB` PIC 9(8) (group: DD `99`, MM `99`, YYYY `9999`).
  - `INQCUST-CREDIT-SCORE` PIC 999.
  - `INQCUST-CS-REVIEW-DT` PIC 9(8) (group: DD `99`, MM `99`, YYYY `9999`).
- Status/return fields:
  - `INQCUST-INQ-SUCCESS` PIC X — `Y` success, `N` failure.
  - `INQCUST-INQ-FAIL-CD` PIC X — `0` no failure / success, `1` customer not found,
    `2` storm-drain (handled VSAM RLS abend), `9` unable to browse for the
    last/highest customer (named-counter lookup failed, e.g. empty file).

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|-----------|------|------------------------|-------|
| CUSTOMER  | VSAM | R | Keyed `READ` by sort code + customer number; `STARTBR`/`READPREV`/`ENDBR` browse to find the highest customer number for the random and last-customer paths. |
| ABNDFILE  | VSAM | W (indirect) | Only on the abend path, via `EXEC CICS LINK PROGRAM('ABNDPROC')` before `EXEC CICS ABEND ABCODE('CVR1')`. |

## Branch / decision map
| Branch id | Condition | Observable result |
|-----------|-----------|-------------------|
| `happy_path` | `INQCUST-CUSTNO` is an explicit number that exists in CUSTOMER. | `INQ-SUCCESS='Y'`, `INQ-FAIL-CD='0'`, full record returned. |
| `not_found` | Explicit number that does not exist (keyed `READ` → `NOTFND`). | `INQ-SUCCESS='N'`, `INQ-FAIL-CD='1'`, `INQCUST-CUSTNO` echoed, `NAME`/`ADDR` set to spaces. |
| `last_customer` | `INQCUST-CUSTNO = 9999999999`; browse resolves the highest customer, keyed read succeeds. | `INQ-SUCCESS='Y'`, `INQ-FAIL-CD='0'`, highest customer's record returned. |
| `random_customer` | `INQCUST-CUSTNO = 0000000000`; browse resolves highest, a random number ≤ highest is generated and read. | `INQ-SUCCESS='Y'`, `INQ-FAIL-CD='0'`, the randomly selected (here deterministically pinned) customer returned. |
| `ncs_browse_fail` | `INQCUST-CUSTNO = 9999999999` (or `0`) but the `STARTBR`/`READPREV` browse for the highest customer fails (e.g. empty CUSTOMER file). | `INQ-SUCCESS='N'`, `INQ-FAIL-CD='9'`. |
| `storm_drain` | A VSAM RLS abend (`AFCR`/`AFCS`/`AFCT`) is raised during the read and handled by `ABEND-HANDLING`. | `INQ-SUCCESS='N'`, `INQ-FAIL-CD='2'`, task returns (rolled back) without re-abending. |

## Failure modes
- **Fail code `1` (not found):** keyed `READ FILE('CUSTOMER')` returns `DFHRESP(NOTFND)`
  for an explicit (non-0/non-9s) customer number. Reproduced by reading a key absent
  from the seeded CUSTOMER file.
- **Fail code `9` (browse failure):** `GET-LAST-CUSTOMER-VSAM` `STARTBR`/`READPREV`
  returns a non-`NORMAL` response (e.g. `NOTFND` on an empty file). Reproduced by
  requesting `9999999999`/`0` against an empty CUSTOMER file.
- **Fail code `2` (storm drain):** `ABEND-HANDLING` catches abend codes `AFCR`/`AFCS`/
  `AFCT` (VSAM RLS), issues `SYNCPOINT ROLLBACK`, sets `INQ-FAIL-CD='2'` and returns
  rather than re-abending. Reproduced by injecting one of those abend codes on the read.
- **Hard abend `CVR1`:** any other non-`NORMAL` response on the keyed `READ` builds an
  `ABNDINFO` record, `LINK`s to `ABNDPROC`, and issues `EXEC CICS ABEND ABCODE('CVR1')`.
  (Not a returnable fail code; characterized via the abend code rather than the COMMAREA.)

## Nondeterminism & injection strategy
- **`FUNCTION RANDOM(EIBTASKN)` / `FUNCTION RANDOM` (random-customer path,
  `GENERATE-RANDOM-CUSTOMER` / `-AGAIN`):** picks a random customer number
  `((highest - 1) * RANDOM) + 1`. Injection: fixed RANDOM seed `1` and `EIBTASKN`
  `0000001` per the conventions. To make the golden fully reproducible *independent* of
  the runtime's seeded draw, the `random_customer` fixture seeds CUSTOMER with exactly
  one customer numbered `0000000001`, so `highest = 1` and the expression collapses to
  `((1 - 1) * RANDOM) + 1 = 1` for any RANDOM value.
- **`EXEC CICS DELAY FOR SECONDS(3)` (SYSIDERR retry loops):** treated as a no-op (zero
  wait) by the harness. Not exercised on the happy/not-found paths.
- **`EXEC CICS ASKTIME` / `FORMATTIME` (`POPULATE-TIME-DATE`, abend path only):** fixed
  instant `2020-01-01 00:00:00`, abstime `0`. Only reached on the abend path.
- **`EXEC CICS ASSIGN APPLID` (abend path only):** fixed literal `CICSTEST`.
- **VSAM `READPREV` RIDFLD feedback:** the browse relies on `READPREV` updating the
  RIDFLD to the actual key read; the harness's VSAM stub must reproduce this so the
  highest customer number is returned.

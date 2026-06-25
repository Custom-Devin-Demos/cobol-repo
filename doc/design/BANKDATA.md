# BANKDATA

## Purpose
BANKDATA is the batch seed-data generator for the CBSA application. Driven by JCL,
it parses a PARM string describing a range of customer keys to generate, resets
(DELETE-then-INSERT) the bank's data for the configured sort code, then fabricates
synthetic customers and their accounts: it WRITEs CUSTOMER records to the VSAM KSDS
and INSERTs ACCOUNT rows and CONTROL bookkeeping rows into Db2. The fabricated names,
addresses, dates of birth, credit scores, account counts, balances and open dates are
produced with `FUNCTION RANDOM`, so the program is heavily nondeterministic unless the
RNG and clock are pinned (see the injection section).

## Role
batch.

## Transaction ID
N/A — batch (JCL `BANKDATA`, member `etc/install/base/installjcl/BANKDATA.jcl`,
step `BANKDAT5` runs `PGM=IKJEFT01` → `RUN PROGRAM(BANKDATA)`).

## COMMAREA contract
BANKDATA has **no COMMAREA**. Its input seam is the JCL `PARM` (passed via the
standard `01 PARM-BUFFER` linkage area) plus the initial datastore state; its output
seam is the resulting CONTROL / ACCOUNT / CUSTOMER state. The fixture schema is adapted
per the conventions doc: the PARM string is placed under `commarea_in` with key
`PARM-BUFFER`, and datastores are seeded/observed normally.

- Copybook: none (linkage is `01 PARM-BUFFER` defined in-program).
- Inputs:
  - `PARM-BUFFER`:
    - `PARM-LENGTH` `PIC 9(4) BINARY` — length of the PARM text.
    - `PARM` `PIC X(256)` — comma/space delimited string
      `'fffffff,ttttttt,sssssss,rrrrrrrrrrrrrrrr'` UNSTRINGed into:
      - `START-KEY` `PIC 9(10)` — first customer number to generate.
      - `END-KEY` `PIC 9(10)` — last customer number to generate.
      - `STEP-KEY` `PIC 9(10)` — increment between generated customer numbers.
      - `RANDOM-SEED` `PIC X(16)` (redefined `PIC 9(16)`) — seed for `FUNCTION RANDOM`.
- Outputs (no return area; the program's "output" is datastore mutation):
  - CUSTOMER VSAM records (one per generated key, plus one `CTRL` control record).
  - ACCOUNT Db2 rows (1–4 per customer; see branch map).
  - CONTROL Db2 rows `<sortcode>-ACCOUNT-LAST` and `<sortcode>-ACCOUNT-COUNT`.
- Status/return fields: there is no COMM-SUCCESS / COMM-FAIL-CODE. Failure is signalled
  through the batch `RETURN-CODE` (the JCL condition code). `RETURN-CODE = 12` is the
  only non-zero value set; `RETURN-CODE = 0` on success.

The fixed sort code is `987654` (`src/base/cobol_copy/SORTCODE.cpy`,
`77 SORTCODE PIC 9(6) VALUE 987654`).

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|-----------|------|------------------------|-------|
| CUSTOMER  | VSAM (KSDS) | W | `OPEN OUTPUT` then `WRITE` one record per generated key, plus a final `CTRL` control record with key sort code `000000`, number `9999999999`. Layout `src/base/cobol_copy/CUSTOMER.cpy`; control record layout `CUSTCTRL.cpy`. |
| ACCOUNT   | Db2 table | D, W | `DELETE FROM ACCOUNT WHERE ACCOUNT_SORTCODE = '987654'` during reset, then `INSERT` one row per generated account. Layout `ACCDB2.cpy`. |
| CONTROL   | Db2 table | D, W | `DELETE` then `INSERT` the two rows `987654-ACCOUNT-LAST` (= last account number) and `987654-ACCOUNT-COUNT` (= number of accounts). Layout `CONTDB2.cpy`. |

## Branch / decision map
Each branch id below maps to a fixture `<case>`.

| Branch id | Source decision | Outcome characterized |
|-----------|-----------------|-----------------------|
| `happy_path` | valid PARM (`END-KEY >= START-KEY`, `STEP-KEY != 0`), empty datastores | One customer generated; reset deletes find nothing (SQLCODE +100, tolerated); CUSTOMER + ACCOUNT + CONTROL populated; `RETURN-CODE = 0`. |
| `boundary_step_skip` | `PERFORM VARYING NEXT-KEY FROM START-KEY BY STEP-KEY UNTIL NEXT-KEY > END-KEY` with `STEP-KEY > 1` | Demonstrates the loop boundary and sequential account numbering across multiple customers (keys 1, 3, 5). |
| `reset_delete_existing` | `DELETE-DB2-ROWS` against a pre-populated datastore | Rows for sort code `987654` are deleted then re-inserted; rows for a different sort code survive (delete is scoped by `ACCOUNT_SORTCODE`). Characterizes the reset/delete-then-insert path. |
| `loan_negative_balance` | `IF HV-ACCOUNT-TYPE = 'LOAN' OR 'MORTGAGE'` negate balances (requires `NO-OF-ACCOUNTS >= 4`) | The 4th account is type `LOAN`; its available/actual balances are stored negative. Uses a per-fixture RANDOM override (see injection section). |
| `fail_end_lt_start` | `IF END-KEY < START-KEY` | `RETURN-CODE = 12`, `GOBACK` immediately; **no** datastore mutation (returns before `DELETE-DB2-ROWS`). |
| `fail_zero_step` | `IF STEP-KEY = ZERO` | `RETURN-CODE = 12`, `GOBACK` immediately; **no** datastore mutation. |
| `fail_vsam_open` | `IF CUSTOMER-VSAM-STATUS NOT = '00'` after `OPEN OUTPUT CUSTOMER-FILE` | `RETURN-CODE = 12`, `PERFORM PROGRAM-DONE` (`GOBACK`). The reset deletes have already been committed, so ACCOUNT/CONTROL rows for `987654` are gone but **no** new rows are written. Requires harness injection of a non-`'00'` VSAM open status. |

Notes on the random branches:
- `NO-OF-ACCOUNTS = ((5 - 1) * FUNCTION RANDOM) + 1` yields an integer in `1..4`
  (truncated). Because `FUNCTION RANDOM < 1.0`, the maximum is 4, so account type
  index 5 (`MORTGAGE`, interest rate `5.25`, overdraft `WS-ACCOUNT-OVERDRAFT-LIM(5)`)
  is **unreachable** in this program: only types 1–4 (`ISA`, `SAVING`, `CURRENT`,
  `LOAN`) can ever be generated. This is recorded as current behavior, not a defect to fix.
- `GENERATE-OPENED-DATE` retries until `HV-ACCOUNT-OPENED-YEAR > CUSTOMER-BIRTH-YEAR`,
  with a safety cap of 100 attempts after which it forces the open date to equal the
  date of birth. With the pinned RNG the first attempt already satisfies the condition.

## Failure modes
- **PARM validation** (`A010`): `END-KEY < START-KEY` or `STEP-KEY = 0` →
  `MOVE 12 TO RETURN-CODE` and `GOBACK` before any datastore access. Reproduced directly
  by fixtures `fail_end_lt_start` and `fail_zero_step`.
- **VSAM open failure** (`A010`): `OPEN OUTPUT CUSTOMER-FILE` with file status not `'00'`
  → `MOVE 12 TO RETURN-CODE`, `PERFORM PROGRAM-DONE` (`GOBACK`). Reproduced by fixture
  `fail_vsam_open` via an injected open status (`35` = file not found). Note the reset
  deletes are committed before the open, so they persist.
- **VSAM write failure** (main loop and control-record write): file status not `'00'`
  → `RETURN-CODE = 12`, `PROGRAM-DONE`. Not given its own fixture (requires mid-run VSAM
  fault injection owned by the harness); documented here for completeness.
- **Db2 errors**: every `EXEC SQL` is followed by an SQLCODE check.
  - `DELETE-DB2-ROWS` tolerates `SQLCODE = 0` and `+100` (not found); any other SQLCODE
    → `RETURN-CODE = 12`, `PROGRAM-DONE`. The `+100` (empty datastore) path is the
    `happy_path` case.
  - The ACCOUNT `INSERT` SQLCODE check decodes `SQLERRD(3)` reason codes `13172878`
    (TIMEOUT `00C900E`) and `13172872` (DEADLOCK `00C9088`); any non-zero SQLCODE →
    `RETURN-CODE = 12`, `PROGRAM-DONE`. The CONTROL `INSERT` checks log an error but do
    **not** set `RETURN-CODE` or abort. SQL fault injection is owned by the harness;
    these paths are documented but not given fixtures.
- The program does not call ABNDPROC and issues no `EXEC CICS ABEND`; it is pure batch,
  so failures surface only as the job condition code (`RETURN-CODE`).

## Nondeterminism & injection strategy
BANKDATA is dominated by nondeterminism. Every source and its pinned injection:

| Source | Where | Standard injection |
|--------|-------|--------------------|
| `FUNCTION RANDOM(RANDOM-SEED-NUMERIC)` (seeding) and all subsequent `FUNCTION RANDOM` draws | name/initial/surname/title selection, house number, street/town selection, date-of-birth, credit score, credit-score review offset, accounts-per-customer, account open date, available balance | Fixed seed `1` (per conventions §3). **The deterministic harness RANDOM is modelled as returning the constant `0.5` on every evaluation of `FUNCTION RANDOM`** (with seed `1`). This makes every generated field a closed-form function of the field's formula and keeps the golden rows reviewable. Truncation is toward zero (COBOL `COMPUTE` without `ROUNDED`). The `loan_negative_balance` fixture overrides this with the constant `0.9` (documented in that fixture's `injections`) so that `NO-OF-ACCOUNTS` reaches 4 and the `LOAN` negative-balance branch is exercised. |
| `FUNCTION CURRENT-DATE` | `GET-TODAYS-DATE` → `WS-TODAY-INT = INTEGER-OF-DATE(CCYYMMDD)` used to compute the credit-score review date | Fixed clock `2020-01-01` (per conventions §3). `WS-TODAY-INT = INTEGER-OF-DATE(20200101)`; review date `= today + WS-REVIEW-DATE-ADD`, converted back with `DATE-OF-INTEGER`. |
| `CEEGMT` / `CEEDATM` (LE date services) | `TIMESTAMP` section — only used for progress `DISPLAY` lines on SYSOUT | Treated as a no-op for characterization: it produces no datastore output, so it is not recorded in goldens. The harness may stub it to the fixed clock. |
| `RETURN-CODE` as job condition code | failure paths | Deterministic given the injections above; recorded in `commarea_out` as `RETURN-CODE`. |

Derived values under the standard stub (`FUNCTION RANDOM = 0.5`, seed 1, clock 2020-01-01),
used by `happy_path`, `boundary_step_skip`, `reset_delete_existing`, `fail_*`:

- Title `TITLE-WORD((35*0.5)+1=18)` = `Mrs`
- Forename `FORENAME((49*0.5)+1=25)` = `Harold`
- Initial `INITIAL-CHARACTER((29*0.5)+1=15)` = `O`
- Surname `SURNAME((49*0.5)+1=25)` = `Hughes`
- House number `(99*0.5)+1=50`; tree `STREET-NAME-TREE((25*0.5)+1=13)` = `Maple`;
  road `STREET-NAME-ROAD((18*0.5)+1=10)` = `Rise`; town `TOWN((49*0.5)+1=25)` = `Plymouth`
- Name = `Mrs Harold O Hughes`; Address = `50 Maple Rise, Plymouth`
- Date of birth `DD=(27*0.5)+1=14`, `MM=(11*0.5)+1=6`, `YYYY=(100*0.5)+1900=1950`
  → `CUSTOMER-DATE-OF-BIRTH = 14061950`
- Credit score `(998*0.5)+1=500`
- Review offset `(20*0.5)+1=11` → review date `2020-01-12`
  → `CUSTOMER-CS-REVIEW-DATE = 12012020` (stored DD MM YYYY)
- Accounts per customer `NO-OF-ACCOUNTS=(4*0.5)+1=3`
- Account type/rate/overdraft are indexed by the loop counter `WS-CNT` (not random):
  `ISA`/`2.10`/`0`, `SAVING`/`1.75`/`0`, `CURRENT`/`0.00`/`100`
- Account open date `DD=(27*0.5)+1=14`, `MM=(11*0.5)+1=6`,
  `YYYY=((2014-1950)*0.5)+1950=1982` → `1982-06-14`
- Last/next statement dates are literals: `2021-07-01` / `2021-08-01`
- Available = actual balance `(999998*0.5)+1=500000.00` (positive for ISA/SAVING/CURRENT)
- Account numbers come from `WS-ACCOUNT-NUMBER` starting at `1`, incremented per inserted
  account across all customers (sequential, not random).

Derived values under the `loan_negative_balance` override (`FUNCTION RANDOM = 0.9`):
Name `Lord Ulrika  Weber` (initial index 27 → space), Address `90 Willow Street, Gloucester`,
DOB `25101990`, credit score `899`, review date `2020-01-20` → `20012020`,
`NO-OF-ACCOUNTS=(4*0.9)+1=4`, open date `2011-10-25`, balance `899999.20`;
the 4th account (`LOAN`, rate `17.90`, overdraft `0`) stores `-899999.20`.

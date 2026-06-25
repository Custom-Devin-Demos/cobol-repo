# CRECUST

## Purpose
Creates a new customer. It validates the title embedded in the supplied name, runs an
asynchronous credit check by fanning out requests to five credit-agency stubs
(`CRDTAGY1`–`CRDTAGY5`) over a CICS channel and averaging the scores that reply within a
3-second window, validates the date of birth, allocates the next customer number from a
CICS-enqueued control record (the customer "named counter"), writes the new CUSTOMER
VSAM record, updates the control record, and inserts an audit row into the PROCTRAN Db2
table. It is the most nondeterministic program in this group.

## Role
business-logic

## Transaction ID
N/A — invoked via EXEC CICS LINK with COMMAREA. (Driven from the BMS screen program
`BNK1CCS`, transaction `OCCS`; `BANK.csd` only defines `PROGRAM(CRECUST)`. The async
credit check launches transactions `OCR1`–`OCR5`.)

## COMMAREA contract
- Copybook: `src/base/cobol_copy/CRECUST.cpy`
- Inputs (caller sets before invocation):
  - `COMM-NAME` PIC X(60) — new name; first space-delimited token must be a valid title.
  - `COMM-ADDRESS` PIC X(160) — new address.
  - `COMM-DATE-OF-BIRTH` PIC 9(8) as `DDMMYYYY` (group `COMM-BIRTH-DAY`/`-MONTH`/`-YEAR`).
  - (`COMM-SORTCODE` PIC 9(6) is overwritten with the hard-coded `SORTCODE` `987654`.)
- Outputs (program sets on return):
  - `COMM-EYECATCHER` PIC X(4) — `CUST` on success.
  - `COMM-NUMBER` PIC 9(10) — allocated customer number.
  - `COMM-CREDIT-SCORE` PIC 999 — averaged credit score (stubbed `500`).
  - `COMM-CS-REVIEW-DATE` PIC 9(8) as `DDMMYYYY` — credit-score review date (today + a
    seeded random 1–21 day offset on success; today on credit-check error paths).
- Status/return fields:
  - `COMM-SUCCESS` PIC X — `Y` success, `N` failure.
  - `COMM-FAIL-CODE` PIC X — see Failure modes for every value.

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|-----------|------|------------------------|-------|
| CUSTOMER  | VSAM | R / U / W | Reads + rewrites the control record (key `000000`/`9999999999`) to allocate the next number; writes the new customer record. Enqueued via `ENQ`/`DEQ RESOURCE(NCS-CUST-NO-NAME)` (`CBSACUST`). |
| PROCTRAN  | Db2  | W (INSERT) | Inserts a type `OCC` audit row recording the customer creation. |
| ABNDFILE  | VSAM | W (indirect) | Only on the PROCTRAN-insert abend path, via `LINK PROGRAM('ABNDPROC')` before `EXEC CICS ABEND ABCODE('HWPT')`. |
| (channel `CIPCREDCHANN`, containers `CIPA`–`CIPE`) | CICS channel/container | R / W | Async request/reply payloads to/from `CRDTAGY1`–`CRDTAGY5` via `RUN TRANSID OCR1`–`OCR5` + `FETCH ANY`. |

## Branch / decision map
| Branch id | Condition | Observable result |
|-----------|-----------|-------------------|
| `happy_path` | Valid title + DOB; all 5 agencies reply (stubbed `500`); counter allocates `0000000010`; CUSTOMER written, control updated, PROCTRAN inserted. | `SUCCESS='Y'`, `FAIL-CODE=' '`, `COMM-NUMBER=0000000010`, `COMM-CREDIT-SCORE=500`. |
| `fail_code_T` | First token of name is not a recognised title. | `SUCCESS='N'`, `FAIL-CODE='T'`, GOBACK before credit check / datastore access. |
| `fail_code_O` | DOB year `< 1601` or computed age `> 150`. | `SUCCESS='N'`, `FAIL-CODE='O'` (after a successful credit check). |
| `fail_code_Z` | DOB is an impossible calendar date (CEEDAYS rejects it). | `SUCCESS='N'`, `FAIL-CODE='Z'`. |
| `fail_code_Y` | DOB is in the future relative to the fixed clock. | `SUCCESS='N'`, `FAIL-CODE='Y'`. |
| `fail_code_3` | `ENQ` on the customer named counter returns non-`NORMAL`. | `SUCCESS='N'`, `FAIL-CODE='3'`. |
| `fail_code_4` | Control-record READ/REWRITE (named-counter update) returns non-`NORMAL` (e.g. control record absent). | `SUCCESS='N'`, `FAIL-CODE='4'`, DEQ issued. |
| `fail_code_1` | CUSTOMER `WRITE` returns non-`NORMAL`. | `SUCCESS='N'`, `FAIL-CODE='1'`, DEQ; control's `LAST-CUSTOMER-NUMBER` already advanced. |
| `fail_code_A` | `PUT CONTAINER` for a credit-agency request fails. | `SUCCESS='N'`, `FAIL-CODE='A'`. |
| `fail_code_B` | `RUN TRANSID` (async agency launch) fails. | `SUCCESS='N'`, `FAIL-CODE='B'`. |
| `fail_code_C` | `FETCH ANY` returns `NOTFINISHED` (resp2 52) with zero replies retrieved (timeout / no reply). | `SUCCESS='N'`, `FAIL-CODE='C'`, credit score `0`, review date today. |
| `fail_code_D` | `FETCH ANY` returns `INVREQ` (resp2 1) — parent had no children. | `SUCCESS='N'`, `FAIL-CODE='D'`, credit score `0`, review date today. |
| `fail_code_E` | `GET CONTAINER` of a reply payload returns non-`NORMAL`. | `SUCCESS='N'`, `FAIL-CODE='E'`, credit score `0`, review date today. |
| `fail_code_F` | `FETCH ANY` completion status `ABEND`. | `SUCCESS='N'`, `FAIL-CODE='F'`, credit score `0`, review date today. |
| `fail_code_G` | `FETCH ANY` completion status `SECERROR` (or the post-credit-check error flag). | `SUCCESS='N'`, `FAIL-CODE='G'`, credit score `0`, review date today. |
| `fail_code_H` | `FETCH ANY` completion status unrecognised. | `SUCCESS='N'`, `FAIL-CODE='H'`, credit score `0`, review date today. |
| `fail_code_5` | All writes succeed but the final `DEQ` of the named counter fails. | `SUCCESS='N'`, `FAIL-CODE='5'`; CUSTOMER, control and PROCTRAN already persisted. |
| `proctran_insert_fail` | PROCTRAN `INSERT` returns a non-zero SQLCODE. | `EXEC CICS ABEND ABCODE('HWPT')` after `LINK ABNDPROC` + DEQ; UOW backed out. |

## Failure modes
- **Returnable fail codes (`COMM-FAIL-CODE`, `COMM-SUCCESS='N'`):** `T` invalid title;
  `O`/`Z`/`Y` DOB validation (out-of-range/age, impossible date, future date); `3` ENQ
  failure; `4` named-counter control-record READ/REWRITE failure; `1` CUSTOMER WRITE
  failure; `A` PUT CONTAINER failure; `B` RUN TRANSID failure; `C` credit-check timeout
  with no replies; `D` no async children (INVREQ); `E` GET CONTAINER failure; `F` child
  completion `ABEND`; `G` child completion `SECERROR`; `H` unrecognised child completion;
  `5` DEQ failure. Each is reproduced by the matching fixture, using injected CICS
  responses / credit-check stub directives where the condition cannot be created by data
  alone.
- **Abend `HWPT`:** a non-zero SQLCODE on the PROCTRAN `INSERT` builds an `ABNDINFO`
  record, `LINK`s to `ABNDPROC`, DEQs the counter and issues `EXEC CICS ABEND
  ABCODE('HWPT')`. This is characterized via the abend code (not a COMMAREA fail code);
  the UOW is backed out by CICS so all datastore changes roll back.
- **Named-counter side effect on `fail_code_1`:** `UPD-NCS` increments and rewrites the
  control record's `LAST-CUSTOMER-NUMBER` *before* the CUSTOMER WRITE, so a WRITE failure
  leaves the control counter advanced (committed on normal RETURN) while
  `NUMBER-OF-CUSTOMERS` is unchanged and no customer row exists.

## Nondeterminism & injection strategy
- **`FUNCTION RANDOM(WS-SEED)` seeded from `EIBTASKN` (credit-score review date,
  lines 779/883):** review date = today + `((21-1)*RANDOM(seed))+1` days. Injection:
  fixed `EIBTASKN`/seed `1` per the conventions. The resulting offset is the harness's
  seeded `RANDOM(1)` draw; the happy-path golden records it as +1 day (`02012020`) and
  flags it in `notes` for confirmation against a live region. The error paths set the
  review date to *today* (`01012020`), which is fully deterministic under the fixed clock.
- **Stubbed credit agencies (`CRDTAGY1`–`CRDTAGY5` over channel `CIPCREDCHANN`):** each
  returns a fixed credit score `500`; the average of five 500s is `500`. The harness
  supplies the agency replies per the fixture's `injections.credit_check` directive
  (`all_agencies_return_500`, `no_replies_timeout`, `no_children_invreq`,
  `get_container_fail`, `child_abend`, `child_secerror`, `child_unknown_compstatus`,
  `put_container_fail`, `run_transid_fail`).
- **`EXEC CICS DELAY FOR SECONDS(3)` (credit-check wait + SYSIDERR retry loops):** treated
  as a no-op (zero wait) by the harness, so the async window collapses deterministically.
- **`EXEC CICS ASKTIME` / `FORMATTIME` / `FUNCTION CURRENT-DATE` (PROCTRAN date/time,
  review date, age check):** fixed instant `2020-01-01 00:00:00`, abstime `0`. PROCTRAN
  date `01.01.20` (left 8 of the X(10) `01.01.2020` into the CHAR(8) column), time
  `000000`.
- **Customer "named counter":** sourced from the CUSTOMER control record (key
  `000000`/`9999999999`). Pre-seed `LAST-CUSTOMER-NUMBER=0000000009` (and
  `NUMBER-OF-CUSTOMERS=0000000009`) so the next allocation is exactly `0000000010`.
- **`EIBTASKN` (PROCTRAN reference, RANDOM seed):** fixed `0000001`; PROCTRAN reference
  `000000000001`.
- **`APPLID` (abend path):** fixed literal `CICSTEST`.
- **`FETCH ANY` reply ordering / async timing:** non-deterministic in production; the
  harness must deliver the stubbed replies deterministically (all five, in token order)
  so the average and retrieved count are reproducible.

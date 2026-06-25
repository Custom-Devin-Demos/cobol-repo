# CREACC

## Purpose
Creates a new bank account for an existing customer. It validates the customer
(via `INQCUST`), checks the customer does not already hold too many accounts
(via `INQACCCU`), validates the requested account type, allocates the next
account number from the `CONTROL` Db2 table, inserts the new row into the
`ACCOUNT` Db2 table, writes an audit row to the `PROCTRAN` Db2 table, and
returns the fully-populated account in the COMMAREA.

## Role
business-logic

## Transaction ID
N/A — invoked via `EXEC CICS LINK` with COMMAREA. Driven by the Create Account
screen program `BNK1CAC` (transaction `OCAC`). `CREACC` itself is defined only
as a `PROGRAM(CREACC)` in `etc/install/base/installjcl/BANK.csd` (no TRANSACTION).

## COMMAREA contract
- Copybook: `src/base/cobol_copy/CREACC.cpy`

Inputs (caller sets before invocation):
| Field | PIC | Meaning |
|---|---|---|
| COMM-CUSTNO | 9(10) | Owning customer number (must already exist). |
| COMM-SORTCODE | 9(6) | Sort code in the key (the program overwrites the returned value with the literal `SORTCODE` 987654). |
| COMM-ACC-TYPE | X(8) | Account type; must be one of ISA / MORTGAGE / SAVING / CURRENT / LOAN. |
| COMM-INT-RT | 9(4)V99 | Interest rate. |
| COMM-OVERDR-LIM | 9(8) | Overdraft limit. |
| COMM-AVAIL-BAL | S9(10)V99 | Opening available balance. |
| COMM-ACT-BAL | S9(10)V99 | Opening actual balance. |

Outputs (program sets on return):
| Field | PIC | Meaning |
|---|---|---|
| COMM-EYECATCHER | X(4) | `ACCT` on success. |
| COMM-NUMBER | 9(8) | The newly allocated account number. |
| COMM-SORTCODE | 9(6) | Sort code (987654). |
| COMM-OPENED | 9(8) | Account opened date `DDMMYYYY`. |
| COMM-LAST-STMT-DT | 9(8) | Last statement date `DDMMYYYY` (= opened). |
| COMM-NEXT-STMT-DT | 9(8) | Next statement date `DDMMYYYY` (= opened + 30 days). |

Status/return fields:
| Field | PIC | Meaning |
|---|---|---|
| COMM-SUCCESS | X | `Y` = account created, `N` = failed. |
| COMM-FAIL-CODE | X | Failure reason (see Branch / decision map). Space on success. |

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| CONTROL | Db2 | R, U | `SELECT` then `UPDATE` of `<sortcode>-ACCOUNT-LAST` (account-number counter) and `<sortcode>-ACCOUNT-COUNT` (account-count). |
| ACCOUNT | Db2 | W | `INSERT` of the new account row. |
| PROCTRAN | Db2 | W | `INSERT` of the audit row (type `OCA`). |
| CUSTOMER | (via LINK to INQCUST, VSAM) | R | Indirect — customer existence check. Not seeded directly here; stubbed via `INQCUST` link result. |
| (account count) | (via LINK to INQACCCU, Db2) | R | Indirect — count of existing accounts. Stubbed via `INQACCCU` link result. |

`CREACC` `LINK`s to `INQCUST` (customer existence) and `INQACCCU` (account
count). Because the live region is unavailable, the harness stubs the results of
these two links per fixture (`linked_program_stubs`); they are not modelled by
seeding CUSTOMER/ACCOUNT directly.

## Next-account-number derivation (deterministic seeding)
The next account number is read from the `CONTROL` row whose `CONTROL_NAME` is
`"<sortcode>-ACCOUNT-LAST"` (sortcode is the literal `987654` from `SORTCODE.cpy`,
so the name is `987654-ACCOUNT-LAST`). The program does:
`new_number = CONTROL_VALUE_NUM + 1`, then `UPDATE`s that row to the new value.
It then reads/bumps `987654-ACCOUNT-COUNT` the same way.

To make the allocated number deterministic, the fixtures pre-seed:
- `987654-ACCOUNT-LAST` `CONTROL_VALUE_NUM = 100` → **next account number = 101 =
  `00000101`** (the 8 low-order digits of the 16-digit counter).
- `987654-ACCOUNT-COUNT` `CONTROL_VALUE_NUM = 5` → bumped to `6`.

The `boundary_max_account_number` fixture seeds `ACCOUNT-LAST = 99999998` →
allocated number `99999999` (8-digit max).

## Branch / decision map
| Branch id (`<case>`) | Condition | Result |
|---|---|---|
| happy_path | Customer exists, < 10 accounts, valid type, all Db2 ops succeed | ACCOUNT + CONTROL(x2) + PROCTRAN written; COMM-SUCCESS=`Y`, FAIL=` `. |
| boundary_max_balance | As happy_path, balances at max `S9(10)V99` (9999999999.99) | Success; characterizes max decimal. |
| boundary_max_account_number | As happy_path, `ACCOUNT-LAST=99999998` | Allocated account number `99999999`. |
| fail_code_1_customer_not_found | `INQCUST` link fails OR `INQCUST-INQ-SUCCESS ≠ 'Y'` | COMM-SUCCESS=`N`, FAIL=`1`. No datastore change. |
| fail_code_9_account_count_error | `INQACCCU` link RESP ≠ NORMAL, OR `INQACCCU` COMM-SUCCESS=`N` | COMM-SUCCESS=`N`, FAIL=`9`. No datastore change. (Two sub-branches, same code.) |
| fail_code_8_too_many_accounts | `NUMBER-OF-ACCOUNTS > 9` | COMM-SUCCESS=`N`, FAIL=`8`. No datastore change. |
| fail_code_a_invalid_acc_type | Account type not in {ISA,MORTGAGE,SAVING,CURRENT,LOAN} | COMM-SUCCESS=`N`, FAIL=`A`. No datastore change. |
| fail_code_3_enq_failure | `EXEC CICS ENQ` on named counter RESP ≠ NORMAL | COMM-SUCCESS=`N`, FAIL=`3`. No datastore change. |
| fail_code_7_account_insert_failure | `INSERT INTO ACCOUNT` SQLCODE ≠ 0 | COMM-SUCCESS=`N`, FAIL=`7`; DEQ; normal RETURN. **CONTROL updates already committed** (see Failure modes). |
| fail_code_5_deq_failure | `EXEC CICS DEQ` RESP ≠ NORMAL after a successful insert run | COMM-SUCCESS=`N`, FAIL=`5`. ACCOUNT + CONTROL + PROCTRAN all written/committed. |
| abend_hncs_control_failure | `SELECT`/`UPDATE` of either CONTROL row returns SQLCODE ≠ 0 | `EXEC CICS ABEND ABCODE('HNCS')` after `LINK ABNDPROC`. Unit of work rolled back. |
| abend_hwpt_proctran_insert_failure | `INSERT INTO PROCTRAN` SQLCODE ≠ 0 | DEQ; `EXEC CICS ABEND ABCODE('HWPT')` after `LINK ABNDPROC`. Unit of work rolled back. |

## Failure modes
- **COMM-FAIL-CODE values** `1`,`9`,`8`,`A`,`3`,`7`,`5` (see table). The program
  signals these by setting `COMM-SUCCESS='N'` + the code, then `EXEC CICS RETURN`.
  A test reproduces each by arranging the corresponding precondition (stubbed
  link result, invalid type, forced ENQ/DEQ/SQL failure).
- **Abends** `HNCS` (CONTROL read/update failure, raised from `FIND-NEXT-ACCOUNT`)
  and `HWPT` (PROCTRAN insert failure, raised from `WRITE-PROCTRAN-DB2`). Both
  first `LINK` to `ABNDPROC` with the abend info, then `EXEC CICS ABEND` with the
  code. A test reproduces these by forcing the respective Db2 statement to return
  a non-zero SQLCODE.
- **Important UOW characterization:** the fail-code paths use `EXEC CICS RETURN`
  (normal return → implicit syncpoint), so any Db2 work already done *before* the
  failure point is committed. In particular `fail_code_7` commits the two CONTROL
  `UPDATE`s even though the ACCOUNT insert failed. The abend paths roll the whole
  UOW back, so datastores revert to the seeded state.

## Nondeterminism & injection strategy
| Source | Location | Injection |
|---|---|---|
| `EXEC CICS ASKTIME` / `FORMATTIME` (account opened/last/next dates, PROCTRAN date/time) | CALCULATE-DATES, WRITE-PROCTRAN-DB2, POPULATE-TIME-DATE2 | Fixed clock `2020-01-01 00:00:00`, abstime `0` → opened/last `01.01.2020`, next `31.01.2020`, PROCTRAN date `01.01.2020`, time `000000`. |
| `EIBTASKN` (PROCTRAN ref) | WRITE-PROCTRAN-DB2 | `EIBTASKN = 0000001` → `PROCTRAN_REF = 000000000001`. |
| Named counter / next-account-number ordering | ENQ-NAMED-COUNTER, FIND-NEXT-ACCOUNT | Pre-seed CONTROL `987654-ACCOUNT-LAST=100` → allocated number `00000101` (documented above). |
| `EXEC CICS ASSIGN APPLID` (abend info only) | abend paths | Fixed literal `CICSTEST`. |
| Linked-program results (`INQCUST`, `INQACCCU`) | PREMIERE, CUSTOMER-ACCOUNT-COUNT | Not nondeterminism per se but external dependencies; stubbed deterministically per fixture via `linked_program_stubs`. |

There is no `FUNCTION RANDOM` and no `EXEC CICS DELAY` in CREACC.

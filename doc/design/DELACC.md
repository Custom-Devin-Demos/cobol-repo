# DELACC

## Purpose
Deletes an existing bank account. Given an account number in the COMMAREA it
reads the matching `ACCOUNT` Db2 row (keyed on sort code + account number),
deletes it, and writes a `PROCTRAN` Db2 audit row (type `ODA`) recording the
deletion. The deleted account's details are returned in the COMMAREA. If no
matching account exists it returns a "not found" fail code.

## Role
business-logic

## Transaction ID
N/A — invoked via `EXEC CICS LINK` with COMMAREA. Driven by the Display/Delete
Account screen program `BNK1DAC` (transaction `ODAC`), and also called by
`DELCUS` once per account when a customer is deleted. `DELACC` is defined only as
`PROGRAM(DELACC)` in `etc/install/base/installjcl/BANK.csd` (no TRANSACTION).

## COMMAREA contract
- Copybook: `src/base/cobol_copy/DELACC.cpy`

Inputs (caller sets before invocation):
| Field | PIC | Meaning |
|---|---|---|
| DELACC-ACCNO | 9(8) | Account number to delete. |
| DELACC-CUSTNO | X(10) | Customer number (informational; the SELECT keys only on sort code + account number). |

The program keys the read/delete on the literal `SORTCODE` (987654 from
`SORTCODE.cpy`) plus `DELACC-ACCNO`.

Outputs (program sets on return) — populated from the read account row on success:
| Field | PIC | Meaning |
|---|---|---|
| DELACC-EYE | X(4) | `ACCT` of the deleted account. |
| DELACC-CUSTNO / SCODE / ACCNO | | Key + owner of the deleted account. |
| DELACC-ACC-TYPE | X(8) | Account type. |
| DELACC-INT-RATE | 9(4)V99 | Interest rate. |
| DELACC-OPENED / LAST-STMT-DT / NEXT-STMT-DT | 9(8) | Dates `DDMMYYYY`. |
| DELACC-AVAIL-BAL / ACTUAL-BAL | S9(10)V99 | Balances of the deleted account. |

Status/return fields:
| Field | PIC | Meaning |
|---|---|---|
| DELACC-SUCCESS | X | Set to a space on a successful read (never set to `Y`); space otherwise. |
| DELACC-FAIL-CD | X | Untouched by this program (read path uses the DEL-* fields). |
| DELACC-DEL-SUCCESS | X | `Y` = account deleted, `N` = not deleted. |
| DELACC-DEL-FAIL-CD | X | Delete failure reason (see Branch / decision map). Space on success. |

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| ACCOUNT | Db2 | R, D | `SELECT` by sort code + account number, then `DELETE` of the same row. |
| PROCTRAN | Db2 | W | `INSERT` of the audit row (type `ODA`, desc footer `DELETE`). |

## Branch / decision map
| Branch id (`<case>`) | Condition | Result |
|---|---|---|
| happy_path | Account exists; DELETE and PROCTRAN insert both succeed | ACCOUNT row removed, PROCTRAN row added; DELACC-DEL-SUCCESS=`Y`, DEL-FAIL-CD=` `. |
| boundary_negative_balance | As happy_path but the account's actual balance is negative | PROCTRAN_AMOUNT is the negative actual balance; characterizes signed amount. |
| account_not_found | `SELECT` returns SQLCODE `+100` (no row) | DELACC-DEL-SUCCESS=`N`, DEL-FAIL-CD=`1`. No datastore change. |
| fail_code_3_delete_failure | `DELETE FROM ACCOUNT` SQLCODE ≠ 0 | DELACC-DEL-SUCCESS=`N`, DEL-FAIL-CD=`3`; PROCTRAN not written; normal RETURN/GOBACK. |
| abend_hrac_account_read_error | `SELECT` returns SQLCODE ≠ 0 and ≠ +100 | `EXEC CICS ABEND ABCODE('HRAC')` after `LINK ABNDPROC`. UOW rolled back. |
| abend_hwpt_proctran_insert_failure | DELETE succeeds but `INSERT INTO PROCTRAN` SQLCODE ≠ 0 | `EXEC CICS ABEND ABCODE('HWPT')` after `LINK ABNDPROC`. UOW (including the DELETE) rolled back. |

## Failure modes
- **DELACC-DEL-FAIL-CD values**: `1` (account not found — SQLCODE +100 on the
  read) and `3` (DELETE failed — non-zero SQLCODE). These set
  `DELACC-DEL-SUCCESS='N'` and return normally (`GOBACK`).
- **Abends** `HRAC` (account read SQLCODE other than 0/+100, raised from
  `READ-ACCOUNT-DB2`) and `HWPT` (PROCTRAN insert failure, raised from
  `WRITE-PROCTRAN-DB2`). Both `LINK` to `ABNDPROC` then `EXEC CICS ABEND`.
- **UOW characterization:** the fail-code paths return via `GOBACK` (normal
  return → implicit syncpoint). `account_not_found` makes no change.
  `fail_code_3` makes no committed change (the failing DELETE leaves the row).
  The abend paths roll the whole UOW back, so the `HWPT` case leaves the ACCOUNT
  row present (the DELETE is undone) and no PROCTRAN row.

## Nondeterminism & injection strategy
| Source | Location | Injection |
|---|---|---|
| `EXEC CICS ASKTIME` / `FORMATTIME` (PROCTRAN date/time) | WRITE-PROCTRAN-DB2, POPULATE-TIME-DATE | Fixed clock `2020-01-01 00:00:00`, abstime `0` → PROCTRAN date `01.01.2020`, time `000000`. |
| `EIBTASKN` (PROCTRAN ref) | WRITE-PROCTRAN-DB2 | `EIBTASKN = 0000001` → `PROCTRAN_REF = 000000000001`. |
| `EXEC CICS ASSIGN APPLID` (abend info only) | abend paths | Fixed literal `CICSTEST`. |

There is no `FUNCTION RANDOM`, no named counter, and no `EXEC CICS DELAY` in
DELACC. The account dates carried into the PROCTRAN description come from the
seeded ACCOUNT row, so they are deterministic given the seed.

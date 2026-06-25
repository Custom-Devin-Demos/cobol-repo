# ABNDPROC

## Purpose
Centralized abend handler. A program that hits an unrecoverable error populates an abend-info
COMMAREA (applid, transaction id, date, time, abend code, failing program, EIBRESP/RESP2,
SQLCODE, and a free-form description) and `EXEC CICS LINK`s to ABNDPROC. ABNDPROC copies that
COMMAREA verbatim into its working storage and `EXEC CICS WRITE`s it as one record to the
`ABNDFILE` VSAM (KSDS) audit file, so all abends can be reviewed from a single place.

## Role
utility (abend audit / error-logging handler)

## Transaction ID
N/A — invoked via EXEC CICS LINK with COMMAREA. `BANK.csd` defines `PROGRAM(ABNDPROC)` but no
transaction maps to it; failing programs LINK to it (`WS-ABEND-PGM = 'ABNDPROC'`).

## COMMAREA contract
- Copybook: `src/base/cobol_copy/ABNDINFO.cpy` (the same layout is redefined inline in
  ABNDPROC's `LINKAGE SECTION` as `DFHCOMMAREA`). The record is also the ABNDFILE record
  layout (RECORDSIZE 681, KEYLENGTH 12).
- Inputs (all set by the caller before LINK):
  | Field | PIC | Meaning |
  |---|---|---|
  | `ABND-UTIME-KEY` | `S9(15) COMP-3` | Store-clock abstime; first 8 bytes of the VSAM key. |
  | `ABND-TASKNO-KEY` | `9(4)` | Task number (low 4 digits of `EIBTASKN`); last 4 bytes of the key. |
  | `ABND-APPLID` | `X(8)` | CICS region applid of the abending task. |
  | `ABND-TRANID` | `X(4)` | Transaction id that was running. |
  | `ABND-DATE` | `X(10)` | Date string `DD.MM.YYYY`. |
  | `ABND-TIME` | `X(8)` | Time string `HH:MM:SS`. |
  | `ABND-CODE` | `X(4)` | Application abend code (e.g. `HWPT`). |
  | `ABND-PROGRAM` | `X(8)` | Name of the program that abended. |
  | `ABND-RESPCODE` | `S9(8) DISPLAY SIGN LEADING SEPARATE` | EIBRESP at abend (9 chars: sign + 8 digits). |
  | `ABND-RESP2CODE` | `S9(8) DISPLAY SIGN LEADING SEPARATE` | EIBRESP2 at abend. |
  | `ABND-SQLCODE` | `S9(8) DISPLAY SIGN LEADING SEPARATE` | SQLCODE at abend (0 if not SQL-related). |
  | `ABND-FREEFORM` | `X(600)` | Free-form description of the failure. |
- Outputs: ABNDPROC does **not** modify the COMMAREA. The returned COMMAREA equals the input
  COMMAREA byte-for-byte.
- Status/return fields: **none**. The COMMAREA (`ABNDINFO.cpy`) has no `COMM-SUCCESS` /
  `COMM-FAIL-CODE` field. ABNDPROC signals a write failure only by `DISPLAY` to the region log;
  the caller is not informed via the COMMAREA. (The internal `WS-CICS-RESP` from
  `EXEC CICS WRITE` drives the only branch but is not surfaced to the caller.)

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| ABNDFILE | VSAM KSDS | W | `EXEC CICS WRITE FILE('ABNDFILE') FROM(WS-ABND-AREA) RIDFLD(ABND-VSAM-KEY)`. Key = `ABND-VSAM-KEY` (12 bytes); record = full `ABNDINFO` layout (681 bytes). |

## Branch / decision map
| Branch id | Condition | Expected behaviour |
|---|---|---|
| `happy_path` | `EXEC CICS WRITE` returns `WS-CICS-RESP = DFHRESP(NORMAL)` | The abend record is written to ABNDFILE (a new row appears in `datastore_after`); ABNDPROC performs `GET-ME-OUT-OF-HERE` and `EXEC CICS RETURN`. COMMAREA unchanged. |
| `write_failure` | `EXEC CICS WRITE` returns `WS-CICS-RESP NOT= DFHRESP(NORMAL)` (e.g. `DUPREC` when a record with the same 12-byte key already exists) | ABNDPROC `DISPLAY`s the "Unable to write to the file ABNDFILE" diagnostics and takes the early `EXEC CICS RETURN`; **no** record is written (ABNDFILE unchanged). COMMAREA unchanged. |

## Failure modes
- The only failure ABNDPROC detects is a non-NORMAL response from `EXEC CICS WRITE` to
  ABNDFILE. It does not abend, does not LINK onward, and does not set a COMMAREA fail code; it
  emits `DISPLAY` diagnostics (RESP/RESP2) to the region log and returns. A test reproduces
  this by seeding ABNDFILE with a record whose key equals the fixture's `ABND-VSAM-KEY`, so the
  write returns `DUPREC` (a `NOTAUTH`/`DISABLED`/`IOERR` response would behave identically:
  no write, early return).

## Nondeterminism & injection strategy
ABNDPROC itself contains **no** nondeterminism: it issues no `FUNCTION RANDOM`, no
`CURRENT-DATE`, no `ASKTIME`/`FORMATTIME`, no `EXEC CICS ASSIGN APPLID`, and reads no
`EIBTASKN`. Every time/date/applid/task/utime value it persists arrives **pre-computed in the
input COMMAREA**; the caller is the one that runs `ASKTIME`/`FORMATTIME`/`ASSIGN APPLID` and
stamps the abstime. The audit record is therefore made deterministic by setting those COMMAREA
**input** fields to the standard fixed injection values from `SAFETY_NET_CONVENTIONS.md` §3:

| Source (computed upstream, supplied via COMMAREA) | Standard injection | Field value used in fixtures |
|---|---|---|
| Clock / `ASKTIME` abstime → `ABND-UTIME-KEY` | Fixed instant `2020-01-01 00:00:00`, abstime `0` | `ABND-UTIME-KEY` = `000000000000000` |
| `FORMATTIME` date → `ABND-DATE` | Fixed clock `2020-01-01` (`DD.MM.YYYY`) | `ABND-DATE` = `01.01.2020` |
| `FORMATTIME` time → `ABND-TIME` | Fixed clock `00:00:00` | `ABND-TIME` = `00:00:00` |
| `EIBTASKN` → `ABND-TASKNO-KEY` | `EIBTASKN` = `0000001` | `ABND-TASKNO-KEY` = `0001` |
| `EXEC CICS ASSIGN APPLID` → `ABND-APPLID` | Fixed applid `CICSTEST` | `ABND-APPLID` = `CICSTEST` |

Because ABNDPROC copies the COMMAREA straight into the written record, fixing these input
fields fully determines the row written to ABNDFILE. No `EXEC CICS DELAY`, named counter, or
RANDOM seed is involved.

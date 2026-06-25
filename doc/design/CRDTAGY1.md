# CRDTAGY1

## Purpose
CRDTAGY1 is a dummy ("stub") credit-agency program in the CBSA sample bank. It is invoked
asynchronously by the customer-creation program `CRECUST` to simulate an external credit check.
It reads a customer record from a CICS channel/container, waits a random 0–3 seconds to emulate
a real agency's variable response time, generates a random credit score between 1 and 999, writes
the score back into the same container, and returns. The five `CRDTAGY{1..5}` programs are
near-identical; they differ only in the container name they read/write (see below) and their
driving transaction id.

## Role
credit-agency-stub.

## Transaction ID
`OCR1` (defined in `etc/install/base/installjcl/BANK.csd`). Driven asynchronously by `CRECUST`
via `EXEC CICS RUN TRANSID(OCR1) CHANNEL(CIPCREDCHANN)`. The program itself is also defined as
`PROGRAM(CRDTAGY1)` in the same CSD group.

## COMMAREA contract
- Copybook: channel/container `CIPCREDCHANN` / `CIPA` (no COMMAREA copybook; no datastore).
  The container payload is the working-storage structure `WS-CONT-IN` (length 261 bytes):

  | Field | PIC | Notes |
  |---|---|---|
  | WS-CONT-IN-EYECATCHER | X(4) | record marker, e.g. `CUST` |
  | WS-CONT-IN-SORTCODE | 9(6) DISPLAY | branch sort code (key) |
  | WS-CONT-IN-NUMBER | 9(10) DISPLAY | customer number (key) |
  | WS-CONT-IN-NAME | X(60) | customer name |
  | WS-CONT-IN-ADDRESS | X(160) | customer address |
  | WS-CONT-IN-DATE-OF-BIRTH | 9(8) | DDMMYYYY |
  | WS-CONT-IN-CREDIT-SCORE | 999 | **output** field — set by this program |
  | WS-CONT-IN-CS-REVIEW-DATE | 9(8) | credit-score review date |
  | WS-CONT-IN-SUCCESS | X | pass-through (not set by this program) |
  | WS-CONT-IN-FAIL-CODE | X | pass-through (not set by this program) |

- Inputs (caller `CRECUST` PUTs into container `CIPA`): the full `WS-CONT-IN` layout with
  customer key/name/address/DOB populated and `WS-CONT-IN-CREDIT-SCORE` typically `000`.
- Outputs (this program PUTs back into the same container): identical layout with
  `WS-CONT-IN-CREDIT-SCORE` filled in (1–999). No other field is modified.
- Status/return fields: this program does **not** set `WS-CONT-IN-SUCCESS` / `WS-CONT-IN-FAIL-CODE`;
  they pass through unchanged. Failure is signalled out-of-band (abend) rather than via a fail code
  (see Failure modes).

## Datastores touched
| Datastore | Type | Access (R / W / U / D) | Notes |
|---|---|---|---|
| (none) | — | — | No VSAM file or Db2 table is read or written. The only I/O seam is the channel/container `CIPCREDCHANN`/`CIPA`. On the DELAY-failure path the program LINKs `ABNDPROC`, which writes the `ABNDFILE` VSAM dataset — that mutation is characterized in `ABNDPROC`'s own tests, not here. |

## Branch / decision map
| Branch id (`<case>`) | Trigger | Observable behavior |
|---|---|---|
| `happy_path` | DELAY, GET and PUT all return NORMAL | Random credit score (standard fixed value 500) written into container `CIPA`; `EXEC CICS RETURN`. |
| `get_container_fail` | `EXEC CICS GET CONTAINER` RESP ≠ NORMAL | DISPLAY error; `GET-ME-OUT-OF-HERE` → `EXEC CICS RETURN`. No score computed, container unchanged. |
| `put_container_fail` | `EXEC CICS PUT CONTAINER` RESP ≠ NORMAL (after a successful GET) | Score computed in working storage but DISPLAY error and RETURN; channel container NOT updated. |
| `delay_abend` | `EXEC CICS DELAY` RESP ≠ NORMAL | Build `ABNDINFO-REC`, `EXEC CICS LINK PROGRAM('ABNDPROC')`, then `EXEC CICS ABEND ABCODE('PLOP')`. No GET/PUT. |

## Failure modes
- **GET/PUT CONTAINER failure** (`WS-CICS-RESP NOT = DFHRESP(NORMAL)`): the program writes a
  diagnostic via `DISPLAY` and performs `GET-ME-OUT-OF-HERE` (a plain `EXEC CICS RETURN`). There is
  no fail-code field; the only observable effect is the absence of a credit-score update in the
  container. Reproduced in tests by injecting a non-NORMAL RESP on the GET (`get_container_fail`)
  or PUT (`put_container_fail`).
- **DELAY failure / abend** (`delay_abend`): if `EXEC CICS DELAY` returns a non-NORMAL RESP, the
  program captures `EIBRESP`/`EIBRESP2`, `ASSIGN`s APPLID and PROGRAM, populates `ABNDINFO-REC`
  (date/time via ASKTIME/FORMATTIME, `ABND-CODE='PLOP'`), `EXEC CICS LINK PROGRAM('ABNDPROC')`,
  and finally `EXEC CICS ABEND ABCODE('PLOP')`. Reproduced by injecting a non-NORMAL RESP on the
  DELAY. `SQLCODE` is not used (no Db2).

## Nondeterminism & injection strategy
This program is built around nondeterminism — it is the whole point of the stub.

| Source | In source | Injection (per `SAFETY_NET_CONVENTIONS.md` §3) |
|---|---|---|
| `MOVE EIBTASKN TO WS-SEED` (seeds the RNG) | A010 | Fixed `EIBTASKN = 0000001`. |
| `FUNCTION RANDOM(WS-SEED)` → delay amount: `WS-DELAY-AMT = ((3-1) * RANDOM(seed)) + 1` (integer 1–2) | A010 | Fixed RANDOM seed = 1; DELAY value is irrelevant because DELAY is treated as a no-op. |
| `EXEC CICS DELAY FOR SECONDS(WS-DELAY-AMT)` | A010 | Treated as a no-op (zero wait) by the harness. |
| `FUNCTION RANDOM` (no seed) → credit score: `WS-NEW-CREDSCORE = ((999-1) * RANDOM) + 1` (PIC 999, 1–999) | A010 | Same seeded RNG stream (seed=1). Standard fixed credit score **500** is recorded in the goldens (conventions §3). The exact `FUNCTION RANDOM(1)` output is RNG-implementation-dependent and must be confirmed against a live region. |
| `EXEC CICS ASKTIME` / `FORMATTIME` (abend path only) | POPULATE-TIME-DATE | Fixed clock `2020-01-01 00:00:00`, abstime `0`. |
| `EXEC CICS ASSIGN APPLID` (abend path only) | A010 | Fixed `APPLID = CICSTEST`. |

With these injections the happy-path golden is fully reproducible: credit score = 500, all other
container fields unchanged, normal RETURN.

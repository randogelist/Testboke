# Test 01 — Leaner API flow

**Status: verified with simulated compilers.** The reusable contract is
[TEST01-api-flow.json](TEST01-api-flow.json); the completed run is retained in
[reports/last-e2e.json](../reports/last-e2e.json).

## Purpose

Exercise the whole worker conversation and automatic delivery: register a Leaner,
submit pieces, read both compiler states, snap one lock, persist the snapshot and
publish a new Testboke branch through the API's publisher.

## Procedure and acceptance

| Stage | Required observation |
| --- | --- |
| Register | Prompt/worker identity, CASE016, exact provider/base and output branch are frozen. |
| Submit | Twelve 25-line replacements, alternating six WRONG and six CORRECT patches; three microgoals each. |
| Observe | Both results are request-bound; each compiler tail has at most 15 lines. The first eleven candidates FAIL. |
| Lock | The final candidate has both PASS results for the same attempt/source and satisfies the fixture gate. One lock snaps. |
| Store | The exact DUMMY JSON snapshot and manifest are persisted and read back successfully. |
| Publish | The publisher creates `test/case016-<registration_id>` from the frozen base and verifies source, manifest, parent and tree. |
| Replay | Repeating the final request does not create new work; earlier failed history remains failed and unpublished. |

The client uses only `RESET_TARGET`, `FEED` and `STATUS`. It neither calls GitHub
nor invokes a publication endpoint. The manager continues the delivery workflow.

Compiler 1 compares the candidate hash with the expected fixture; compiler 2 checks
for deliberate fault markers. These are two simulated checks in one compiler
container. Neither check parses or compiles Lean.

## Recorded result

[Netcup run 45742102802](https://github.com/randogelist/workflows-paradise/actions/runs/45742102802)
passed all 119 client checks. Independent GitHub readback passed 17 checks.
The actual publisher-created [result branch](https://github.com/randogelist/Testboke/tree/test/case016-7ffc8c77-02dd-4e4e-bdf2-4978c7bae52d)
contains the exact Lean source and evidence manifest.

The stored result is a **7,020-byte JSON snapshot**. The separately stored Docker
image archive contains the runtime services. Neither is a compiled Lean theorem
binary; `binary_published`, `lean_executed` and `proof_verified` remain false.

Separate Netcup regressions passed 299 lock-gate checks, 152 publication checks
and 13 publisher checks. The latter use isolated processes, mock callbacks or a
bare Git remote, as recorded in the JSON contract. They do not represent additional
live GitHub fault-injection runs.

The client waited briefly before polling the final attempt, but this run does not
prove completion before the first subsequent `STATUS` call. Test 02 specifies a
separate observation for autonomous delivery.

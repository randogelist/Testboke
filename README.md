# Testboke

Use [CI_ROUTING.json](CI_ROUTING.json) for new provider work on WSL-Leaner. The native cache on E: holds generated binaries. GitHub artifact uploads and Netcup dispatch are disabled.

New provider work targets the private WSL2 distribution Leaner on E:. If the runner is unavailable, the work stays pending. Netcup dispatch and fallback are retired. This routing change does not authorize Lean, Lake or kernel execution.

## Historical test profiles

The commands, host assignments and publication descriptions below document the retired test system. Use the local static readers to inspect the retained fixtures and results.

End-to-end test repository for a GPT Leaner: register, submit Lean pieces,
observe the two compiler states, and let the API publish the completed test
result automatically.

Current convention: GPT keeps its three microgoals in its own reasoning; they are
not required submission metadata. The current Test03 client candidate omits
`microgoals` from newly created FEED requests. Persisted requests replay their exact
original bodies. The executed, frozen cohorts historically submitted three
microgoals; their specifications, assignments and evidence remain unchanged.
This client adjustment has not been executed as a new test cohort. A future run
must adopt the compatible amended API and a fresh assignment. Its
[isolated API contract regression](https://github.com/randogelist/workflows-paradise/blob/main/API/Docker_adapter/parallel_run/last-feed-contract.json)
passed 129 checks; the frozen running workers retain their original API pins.

The first testcase uses the deployed dummy compiler profile. API transport,
durable state, binary storage and GitHub branch publication are real operations.
The two compiler verdicts are simulations; this test does not establish a Lean
proof, certified binary, unconditional theorem or production `SUCCESS_SNAP`.

## Test specifications

- [Test 01: API flow](spec/TEST01-api-flow.md) — documents the verified dummy run; [JSON contract](spec/TEST01-api-flow.json).
- [Test 02: lock, binary and GitHub](spec/TEST02-lock-binary-github.md) — verified real Lean artifact production, import and publication; [JSON contract](spec/TEST02-lock-binary-github.json).
- [Test 03: six-worker setup](spec/TEST03-six-worker-setup.md) — `SETUP_READY`; six ARMED workers, 136 passing setup checks; [JSON contract](spec/TEST03-six-worker-setup.json).
- [Test 03: concurrent execution](spec/TEST03-six-worker-execution.md) — frozen PASS; six real binary deliveries and 1,337 checks; [timings](reports/test03-timings.md).

Test 02 has a separate implementation and [runtime assignment](testcase02.json).
Its [retained Netcup report](reports/test02-last-e2e.json) records a passing genuine
compiled binary delivery run. Test01 and its original provider pin remain separate.

Test02 is frozen as **TEST02-REAL-LEAN-BINARY-V1-20261126**. The
[frozen manifest](frozen/test02-v1.json) retains the exact source and evidence pins;
[timing measurements](reports/test02-timings.md) record the observed durations.
The current assignment disables execution. A reviewed replay uses the immutable
executed assignment at `5672905bf65ae6e1a197a564a4f462dff87ede0c` and its frozen
provider pin. Future behavior changes require a new version while preserving this
baseline and result. This is a freeze of versioned pins, not GitHub administrative
branch protection or a server disk snapshot.

## Verified Test02 run

[Netcup execution 45749830067](https://github.com/randogelist/workflows-paradise/actions/runs/45749830067)
passed 150 end-to-end checks, 14 fault scenarios with 65 checks, and 53 history
checks after restarting the API and delivery services. Twelve actual submissions
produced eleven failures followed by an audited dual compiler PASS. One lock
snapped, the persistent database stored the compiled package, a fresh Docker
consumer imported its binaries, and the publisher created the
[result branch](https://github.com/randogelist/Testboke/tree/test/binary-case016-e2b788eb-8f07-4827-8720-0215613c8c03)
at [64149945](https://github.com/randogelist/Testboke/commit/64149945ca9bd0d5ec2f0099e89bb2c69daaf427).
Publication occurred before the first STATUS after the registered 120-second pause.

The 18,698,240-byte archive was read back from the database and GitHub with matching
bytes and SHA256 `36985db11e424e7e41a4cc6ad95b1d800e9ce39012fe3bd56ea9d70b97953376`.
The happy path used real Netcup compilation, storage and GitHub publication.
Fault cases used isolated API state, temporary bare Git repositories and explicitly
injected transports; actual negative Lean audits and a fresh Docker cache rejection
were also checked. These cases do not establish a live GitHub outage test.

The artifact remains **UNVERIFIED**, with certified admission and theorem supply
disabled. The [report](reports/test02-last-e2e.json) binds runtime provider
`410c42874f5190621c570fe61872ce01f97b6afa` and consumer base
`5672905bf65ae6e1a197a564a4f462dff87ede0c` to the lock, archive and published commit.

## Verified first run

[Netcup run 45742102802](https://github.com/randogelist/workflows-paradise/actions/runs/45742102802) passed: 119 client checks,
152 publication checks, 13 publisher checks and 17 independent GitHub readback checks.
The twelve submissions produced eleven FAILs and then one PASS. Both matching
compiler checks passed, one lock snapped, storage completed and the API publisher
automatically created the [result branch](https://github.com/randogelist/Testboke/tree/test/case016-7ffc8c77-02dd-4e4e-bdf2-4978c7bae52d).

[Retained report](reports/last-e2e.json) binds registration, compiler results, lock,
artifact, source pins and published commit. The client used only RESET_TARGET, FEED
and STATUS. This is a DUMMY compiler run with real storage and GitHub publication.

## One test cycle

1. The coordinator pins this repository and the provider commit in
   [testcase.json](testcase.json), and provisions the matching publication policy.
2. The [Leaner client](client/leaner.py) registers `CASE016`, its prompt identity,
   the Netcup worker binding and the exact Testboke base commit through the API.
3. The frozen Test01 contract sends twelve patches of 25 lines, with three microgoals per submission; this records the historical test format.
   Six patches are intentionally wrong; six repair those same windows. Whole
   candidate outcomes are expected to be eleven FAILs followed by one PASS.
4. Both compiler checks must pass for the same attempt and source.
   `success_lock` snaps once, and the API queues snapshot storage.
5. Once storage is verified, the persistent publisher creates
   `test/case016-<registration_id>` from the frozen base. It publishes the exact
   Lean source and evidence manifest, then verifies the remote commit and bytes.
6. The client learns `PUBLISHED` through `STATUS`. It does not call GitHub or
   invoke a publishing endpoint. Replays must retain the same lock, artifact and
   publication receipt.

The 50/50 split describes the submitted patch classes, not a 50% compiler success
rate. Earlier corrected windows still leave other intentional faults.

## Running

Execution is restricted to the authorized Netcup host. The coordinator supplies
the exact source pins and a token file; credential values never appear in this
repository or the report.

```sh
TESTBOKE_BASE_COMMIT=<exact-Testboke-checkout> \
TESTBOKE_PROVIDER_COMMIT=<exact-provider-pin> \
API_TOKEN_FILE=/opt/spinal-dummy-lab/secrets/api_token \
TESTBOKE_REPORT_PATH=/opt/spinal-dummy-lab/reports/testboke.json \
python3 client/leaner.py
```

The client calls only `RESET_TARGET`, `FEED` and `STATUS` at
`http://127.0.0.1:19436`. GitHub publication runs independently in the manager's
publisher service. No local Lean/Lake execution or GitHub CI compilation occurs.

`TESTBOKE_E2E_REPORT` records request and response metadata, compiler tails,
matched source hashes, the locked snapshot, chronology and the publication
receipt. It excludes tokens, headers and raw submitted source. A prepared
testcase is not a passing run; retained runtime evidence determines the result.

## Fixture provenance

The target source is Mathlib's Cayley graph module at the exact upstream commit
recorded in [fixture/provenance.json](fixture/provenance.json). The copied source
and its derived test fixture retain the upstream [Apache 2.0 license](fixture/LICENSE.mathlib).
The [reference file](fixture/Target.reference.lean) is source data only.

Static validation is available without starting a service or invoking Lean:

```sh
python3 client/validate.py
```

## Running Test02

[client/test02.py](client/test02.py) uses only the isolated API on localhost19450.
The authenticated Netcup coordinator deploys the exact provider and consumer pins,
verifies genuine Lean compilation and negative audits, then runs the Leaner,
fourteen explicitly scoped fault cases and live restart/history verification.
The client stops polling for the registered 120-second interval after the final
FEED; durable event ordering must establish autonomous publication.

`--verify-history <report>` performs only read-only verification of the existing
registration after the coordinator restarts API and delivery services.
No local Lean execution, CI compilation or manual result-branch publication is used.

## Test03 setup

Test03 is **SETUP_READY**. The [retained Netcup report](reports/test03-setup.json)
records six ARMED workers and 136 passing checks: 10 coordinator checks and 126
worker checks. Deployment took **241.930811 seconds**; concurrent registration
and readiness verification took **3.32948 seconds**. These are setup timings.
Its [assignment](testcase03.json) selects `TEST03_PARALLEL_SETUP_V1` and pins six
separate admission branches, `Test_branches_01` through `Test_branches_06`.
The [setup client](client/test03_setup.py) registers workers on localhost ports
19460–19465 concurrently, then uses STATUS to verify six distinct ARMED identities.
Requests persist on Netcup so deployment retries reuse their original identities.

Admission branches define the worker assignments. Reserved future result names
are `Test_branches_XX_result_<registration_id>`. Setup keeps execution disabled:
it sends no FEED, starts no proof compilation and creates no binary or result
publication. Readiness and registration timings do not establish concurrent
compilation performance. The frozen Test02 baseline and evidence remain separate.

[Execution 45754538138](https://github.com/randogelist/workflows-paradise/actions/runs/45754538138)
used provider `a61094b28387b20e820de5f6aafdf566749f81a1` and consumer
`1edc3b1ce725565dbfbd9fadb22eeb01c8ae454e`. All six admission refs were read back;
the reserved future result refs were not created.

## Test03 concurrent execution — frozen PASS

The [retained execution report](reports/test03-execution.json) records six completed
real Lean workflows and **1,337 passing checks**. Each worker submitted twelve
25-line batches, observed eleven FAILs followed by an audited dual PASS, and
automatically published its verified stored binary package. The six final compiler 1
processes overlapped for **1.887 seconds** on the same Netcup clock.

The run took **406.067199 seconds**, including the mandatory 360-second interval
without polling. All six publications completed before their first later STATUS.
The [timing report](reports/test03-timings.md) separates actual compiler durations
from queue-inclusive storage, reuse and publication times. Six archives total
112,189,440 bytes and remain UNVERIFIED, without certified admission or supply.
The authenticated publisher verified database/Git byte equality; the separate
coordinator GitHub readback passed [358 independent checks](reports/test03-github-readback.json).

[Frozen baseline TEST03-SIX-WORKER-BINARY-V1-20261126](frozen/test03-execution-v1.json)
pins provider `5cb295ab4a32e0bab7da32e9020994b3afb31dbd`, executed consumer
`c73ac5a339d0cae49635eadad7cc52ac0bdd6ad4`, and all six result commits and archive
hashes. The current [execution assignment](testcase03-execution.json) is disabled.
Future execution uses a fresh run identity/root and a newly pinned assignment;
behavior changes receive a new baseline version. This freezes versioned pins,
without creating a server disk snapshot or administrative branch protection.
The earlier setup evidence and frozen Test02 remain retained.

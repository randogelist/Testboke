# Testboke

End-to-end test repository for a GPT Leaner: register, submit Lean pieces,
observe the two compiler states, and let the API publish the completed test
result automatically.

The first testcase uses the deployed dummy compiler profile. API transport,
durable state, binary storage and GitHub branch publication are real operations.
The two compiler verdicts are simulations; this test does not establish a Lean
proof, certified binary, unconditional theorem or production `SUCCESS_SNAP`.

## Test specifications

- [Test 01: API flow](spec/TEST01-api-flow.md) — documents the verified dummy run; [JSON contract](spec/TEST01-api-flow.json).
- [Test 02: lock, binary and GitHub](spec/TEST02-lock-binary-github.md) — designs real Lean artifact production, import and publication; [JSON contract](spec/TEST02-lock-binary-github.json).

Test 02 has a separate implementation and [runtime assignment](testcase02.json).
Its Netcup run evidence determines whether genuine compiled binary delivery passed;
Test01 and its original provider pin remain separate.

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
3. It sends twelve patches of 25 lines, with three microgoals per submission.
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

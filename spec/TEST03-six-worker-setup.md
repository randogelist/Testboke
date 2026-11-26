# Test03: six independent worker registrations

**SETUP_READY on authorized Netcup.** The [retained report](../reports/test03-setup.json)
records six ARMED registrations and 136 passing checks: 10 coordinator and 126
worker checks. It establishes concurrent registration and readiness. No Lean
pieces were sent and no proof compilation was benchmarked.

The [assignment](../testcase03.json) records runtime provider
`a61094b28387b20e820de5f6aafdf566749f81a1` and an exact commit for each admission
branch. Executed consumer `1edc3b1ce725565dbfbd9fadb22eeb01c8ae454e` produced the
[successful run](https://github.com/randogelist/workflows-paradise/actions/runs/45754538138). The
[JSON specification](TEST03-six-worker-setup.json) records the acceptance checks.
The frozen Test02 baseline remains unchanged.

| Slot | Worker | Local API port | Admission branch |
| --- | --- | --- | --- |
| 01 | test03-worker-01 | 19460 | Test_branches_01 |
| 02 | test03-worker-02 | 19461 | Test_branches_02 |
| 03 | test03-worker-03 | 19462 | Test_branches_03 |
| 04 | test03-worker-04 | 19463 | Test_branches_04 |
| 05 | test03-worker-05 | 19464 | Test_branches_05 |
| 06 | test03-worker-06 | 19465 | Test_branches_06 |

Deployment took **241.930811 seconds**. The six concurrent registration tasks,
readiness checks and replay verification finished in **3.32948 seconds** overall.
Their starts spanned 0.001618 seconds and all six task intervals overlapped.

| Slot | Accepted after (seconds) | ARMED after (seconds) | Task complete after (seconds) |
| --- | ---: | ---: | ---: |
| 01 | 0.011928 | 3.033480 | 3.039856 |
| 02 | 0.010032 | 3.018336 | 3.028954 |
| 03 | 0.012304 | 3.122481 | 3.129069 |
| 04 | 0.017025 | 3.249490 | 3.256948 |
| 05 | 0.012646 | 3.262949 | 3.269532 |
| 06 | 0.012560 | 3.120853 | 3.127536 |

Per-worker durations start at that task's concurrent dispatch. Overall registration
time also includes client preparation and final checks. These measurements describe
setup, not proof compilation throughput. All six admission refs were read back;
no reserved result ref was created.

The [setup client](../client/test03_setup.py) starts six registration tasks through
a shared dispatch barrier. Each task uses only `RESET_TARGET` and `STATUS`, waits
for `ARMED`, and checks the API's fresh compiler-health projection. The registered
identity binds the prompt, worker, lease, source baseline, environment, provider,
admission branch and exact admission commit. Result destinations are reserved as
`Test_branches_XX_result_<registration_id>`; this stage publishes no result.

Request and prompt IDs are generated once per slot and provider, then persisted
without credentials under `/opt/spinal-test03/registration-requests`. A deployment
retry reuses those exact requests. Changed admission assignments cannot silently
reuse a previous request. Replayed registration must retain the API-assigned
registration and lease UUIDs.

PASS requires all six registrations to be ARMED with distinct registration, lease,
worker, container and environment identities. Every source stays at revision zero;
the API must report zero accepted FEED requests, attempts and finalizations.
Every `success_lock` stays OPEN, with no stored artifact or publication receipt.
The setup policy disables execution, and the client has no FEED route.

`TEST03_REGISTRATION_REPORT` records the exact source and admission pins, public
identities, readiness checks, per-worker start/acceptance/ARMED/end timings and
overall elapsed time. It excludes tokens, authorization headers and Lean source.
The coordinator supplies `TEST03_PROVIDER_COMMIT`, `TEST03_CONSUMER_COMMIT` and
`TEST03_REPORT_PATH`; tokens remain in each worker's root-owned secrets directory.
All operations run on Netcup. No local Lean/Lake/kernel execution or GitHub CI
compilation occurs.

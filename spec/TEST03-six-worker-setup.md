# Test03: six independent worker registrations

**Prepared; not executed.** This stage sets up six independent Leaner registrations
on authorized Netcup. It measures concurrent registration and readiness. It sends
no Lean pieces and makes no claim about concurrent proof compilation.

The [assignment](../testcase03.json) must contain an exact provider commit and an
exact commit for each admission branch before the client can run. The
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

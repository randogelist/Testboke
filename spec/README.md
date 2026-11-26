# Test specifications

| Test | Question | State |
| --- | --- | --- |
| [TEST01](TEST01-api-flow.md) · [JSON](TEST01-api-flow.json) | Does the Leaner/API conversation reach one lock, storage and automatic GitHub publication? | Verified with simulated compilers. |
| [TEST02](TEST02-lock-binary-github.md) · [JSON](TEST02-lock-binary-github.json) | Does the locked, genuinely compiled Lean artifact survive storage, fresh import and GitHub publication with exactly the same bytes? | PASS on Netcup: 150 end-to-end, 65 fault and 53 restart/history checks. |
| [TEST03](TEST03-six-worker-setup.md) · [JSON](TEST03-six-worker-setup.json) | Can six isolated Netcup workers register concurrently and become ARMED with execution disabled? | SETUP_READY: six ARMED workers; 136 passing setup checks. |

Test03 uses [testcase03.json](../testcase03.json) and
[client/test03_setup.py](../client/test03_setup.py) under `TEST03_PARALLEL_SETUP_V1`.
It pins admission branches `Test_branches_01` through `Test_branches_06` separately.
Reserved future results use `Test_branches_XX_result_<registration_id>`; setup
publishes no result. [Retained evidence](../reports/test03-setup.json) establishes six
ARMED registrations with zero FEED requests, attempts, locks and binaries.
Deployment took 241.930811 seconds and concurrent registration verification took
3.32948 seconds. This stage does not test concurrent
proof compilation or alter the frozen Test02 baseline.

Test 01 records the existing prototype and its evidence. Test 02 specifies the
real Lean integration test. Its separate runtime assignment adopts an exact provider
pin; the [retained Test02 report](../reports/test02-last-e2e.json) establishes the
passing execution. Its happy path used real paired Lean compilation, persistent
storage, fresh binary import and automatic GitHub publication. All fourteen fault
scenarios retain their explicit isolated or injected scope; they do not claim a
live GitHub outage. The resulting artifact remains UNVERIFIED and ineligible for
certified theorem supply.

The passing Test02 baseline is frozen as `TEST02-REAL-LEAN-BINARY-V1-20261126` in
[the frozen manifest](../frozen/test02-v1.json), with
[timing evidence](../reports/test02-timings.md). Current assignment execution is
disabled; reviewed replays use the pinned executed assignment. Behavior changes
receive a new baseline version. This records exact versioned pins, without
configuring GitHub administrative branch protection or taking a server disk snapshot.

`success_lock ↔ binary ↔ GitHub` means a verified identity chain across asynchronous
stages. The publication receipt identifies the stored package; its manifest
identifies the lock, source, target and environment. It does not mean the three
stages complete simultaneously:

```
PUBLISHED ⇒ verified STORED binary ⇒ matched SNAPPED lock
```

After a lock snaps, packaging and publication retry automatically. An outage keeps
the same lock and candidate pending; it cannot authorize a substituted binary or a
false success. Test 02 passes only after the stored and GitHub copies import
successfully in a fresh compatible Netcup worker without rebuilding the target.

The JSON files are test contracts, not accepted API request payloads. All real
Lean, Lake and kernel execution belongs on the authorized Netcup host. Test results
and missing evidence remain distinct from specification/static validation.

[Test03 concurrent execution](TEST03-six-worker-execution.md) / [JSON](TEST03-six-worker-execution.json) defines the separately authorized six-worker FEED, lock, binary and publication test. Initial status: PREPARED_NOT_RUN.

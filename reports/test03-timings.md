# Test03 execution timings

**Authenticated Netcup execution: PASS.** All six workers completed their lock, stored package, fresh import and automatic Git publication. The run passed **1,337 checks**: 11 coordinator and 1,326 worker checks. Across 72 submissions, each worker recorded eleven FAILs followed by one audited dual PASS.

[Retained execution report](test03-execution.json) · [Frozen baseline](../frozen/test03-execution-v1.json) · [Netcup run 45759086598](https://github.com/randogelist/workflows-paradise/actions/runs/45759086598)

Runtime provider: `5cb295ab4a32e0bab7da32e9020994b3afb31dbd`. Executed consumer: `c73ac5a339d0cae49635eadad7cc52ac0bdd6ad4`. These are the executed pins; later documentation commits are separate.

## Overall measurements

| Measurement | Observed value | Scope |
| --- | ---: | --- |
| Deployment | 355.714546 s | Separate deployment operation; not compiler throughput |
| End-to-end client | 406.067199 s | Includes the mandatory 360-second interval without polling |
| Common six-process overlap | 1.887 s | Final compiler 1 processes, same Netcup monotonic clock |
| Concurrent compiler processes | 6 | Authenticated receipt intervals with verified canonical hashes |
| Parent cgroup OOM / OOM-kill increase | 0 / 0 | Observed across this E2E run; not a peak-memory measurement |

The client ran from `2026-11-26T05:03:40.529546+00:00` to `2026-11-26T05:10:26.596715+00:00`. All six publications preceded their first STATUS after the final FEED. The 360-second pause overlaps autonomous delivery and must not be added to the delivery stage times.

## Final compilation and target audits

Seconds below come from actual Lean subprocess intervals. Kernel audits were serialized separately to bound memory; their durations exclude time waiting for the shared audit lane. These are the final successful attempt timings, not totals across all twelve submissions.

| Slot | Compiler 1 | Audit 1 | Compiler 2 | Audit 2 |
| --- | ---: | ---: | ---: | ---: |
| 01 | 1.929 | 1.679 | 1.839 | 1.635 |
| 02 | 2.100 | 1.481 | 1.781 | 1.719 |
| 03 | 1.890 | 2.578 | 2.026 | 1.832 |
| 04 | 2.048 | 1.530 | 1.801 | 1.571 |
| 05 | 1.934 | 1.773 | 1.831 | 1.520 |
| 06 | 2.088 | 1.633 | 1.703 | 1.775 |

## Final attempt delivery

Seconds below are API-server UTC wall-clock differences between retained events. They include queueing, audit-lane and serialized-delivery waits. In particular, lock-to-storage time is not a measurement of storage speed. Full finalization waited for all six locks and then ran one worker at a time.

| Slot | Final FEED → lock | Lock → stored | Stored → reuse | Reuse → Git | Registration → Git |
| --- | ---: | ---: | ---: | ---: | ---: |
| 01 | 17.629 | 129.217 | 34.211 | 7.696 | 233.950 |
| 02 | 22.702 | 5.200 | 35.107 | 7.900 | 116.107 |
| 03 | 14.475 | 276.902 | 36.567 | 8.416 | 381.502 |
| 04 | 19.207 | 69.164 | 32.009 | 8.495 | 174.072 |
| 05 | 16.000 | 225.374 | 34.085 | 8.006 | 328.662 |
| 06 | 20.981 | 173.175 | 34.489 | 8.303 | 282.145 |

Exact event timestamps, ordering domains and six-decimal durations are retained in the report and frozen manifest. Publication order was 02, 04, 01, 06, 05, 03.

## Published result receipts

Each archive is 18,698,240 bytes. The authenticated publisher verified complete database and Git readback byte equality, and a fresh worker imported the stored binaries. A separate [coordinator GitHub readback](test03-github-readback.json) passed 358 checks of admission/result refs, parents, trees, modes, diffs, source/manifest bytes and receipt digests. Archive SHA256 is credited to the authenticated Netcup full-byte readback; the coordinator did not download the archives.

| Slot | Published commit | Archive SHA256 |
| --- | --- | --- |
| 01 | [d5b366e66d4d](https://github.com/randogelist/Testboke/commit/d5b366e66d4d13ad225f97c14aa2f3435919eed5) | `ffe63367b6dabfc9839ab841c474164e2e8535d9e73f17b21ee3ac3b3461b1d2` |
| 02 | [24e9bf5154df](https://github.com/randogelist/Testboke/commit/24e9bf5154dfcbc103e1ab69e92a70b06570f4a4) | `8c6fbf4cd946cf88f3b602b984ccf41f0e5d0633a8d13011458658ed9c723e99` |
| 03 | [27cb74720857](https://github.com/randogelist/Testboke/commit/27cb747208574bb5d75d1af42c5d389c3959db8b) | `3cf9f5c490b46b571da1c9cea958dfd786fd8e40680f95d50a898f48a1387a99` |
| 04 | [1f4d95629a47](https://github.com/randogelist/Testboke/commit/1f4d95629a47fa30e11b1e4a6dc829c7a447a0f8) | `bfcc341ee566c03a031259bf8bb1cffc727011821918e7be0bb4a1ee2f439046` |
| 05 | [f037b15baa45](https://github.com/randogelist/Testboke/commit/f037b15baa45f228b503330598b7e29876def0fe) | `268c917b512544e213c4adaa33d8ea01c068baa23b7021eb578fbe09cee07c93` |
| 06 | [e2571104d0ea](https://github.com/randogelist/Testboke/commit/e2571104d0ea85436a2148f59fda091ce048d484) | `83a93fcff3bd0439a045844e0d614d4ae5aea66152a21c4e73637b85a63db9dd` |

Artifacts remain **UNVERIFIED**, without certified theorem admission or supply. The prior Test02 and Test03 setup evidence remain unchanged. This freezes versioned source and result pins; it does not create a server disk snapshot or configure administrative branch protection.

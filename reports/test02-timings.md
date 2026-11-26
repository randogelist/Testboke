# Frozen Test02 timings

[Frozen baseline](../frozen/test02-v1.json) · [Raw timestamp evidence](test02-timing-observation.json) · [Machine-readable timings](test02-timings.json)

Measured from the already completed Netcup run. No test was rerun for this measurement. The setup is frozen by exact source/environment/artifact pins, and the current main assignment is disabled. Existing services remain running.

| Pipeline step | Seconds |
| --- | ---: |
| Register and arm | 1.635 |
| Client transition to first batch | 0.172 |
| Twelve-batch construction to success_lock | 39.164 |
| Package, store and verify readback | 2.387 |
| Fresh worker verification and binary import | 35.208 |
| Queue Git publication | 0.000107 |
| GitHub publish and verify readback | 7.454 |
| **Registration request → verified GitHub publication** | **86.019** |

The final correct batch required **7.481 s** for the paired compiler/audit cycle. Its FEED acceptance to published result took **52.532 s**. After success_lock, delivery took **45.048 s**.

The pair cycle includes both compiler jobs, audits, transport, API validation and durable output staging. The storage and fresh-worker rows also include their setup/readback work. Separate compiler or upload-only durations were not instrumented. The tiny event gaps do not measure fsync/transaction latency.

| Batch (25 lines) | Outcome | Queue (ms) | Compiler-pair cycle (s) |
| ---: | --- | ---: | ---: |
| 1 | FAIL | 3.190 | 0.638 |
| 2 | FAIL | 3.231 | 3.100 |
| 3 | FAIL | 3.045 | 2.902 |
| 4 | FAIL | 3.996 | 2.795 |
| 5 | FAIL | 3.168 | 2.900 |
| 6 | FAIL | 3.222 | 2.849 |
| 7 | FAIL | 3.462 | 2.901 |
| 8 | FAIL | 2.497 | 2.893 |
| 9 | FAIL | 2.497 | 2.850 |
| 10 | FAIL | 2.860 | 2.952 |
| 11 | FAIL | 3.057 | 3.044 |
| 12 | PASS | 2.873 | 7.481 |

Sum of the twelve compiler-pair cycles: **37.306 s**. Six batches were intentionally correct and six incorrect; cumulative candidate state remained invalid until batch twelve.

| Validation / deployment interval | Seconds |
| --- | ---: |
| Successful deployment root job, existing foundation | 217.623 |
| Complete test root job, including fault suite and restarts | 222.486 |
| Happy-path client, including deliberate no-poll wait | 153.584 |
| Fourteen fault scenarios (65 checks), combined | 50.664 |
| Restart/setup/health interval before history check | 16.054 |
| History verification (53 checks) | 0.127 |

The requested no-poll interval was **120 s**. From the final FEED receipt to the next STATUS arrival we observed **120.001 s**. Publication completed **67.472 s before** that STATUS request. The no-poll interval overlaps compilation and publication; do not sum it again into the pipeline total.

These are single-run wall-clock observations, not CPU timings or benchmark averages. The successful deployment followed earlier setup fixes; no duration here claims to include development, prior failed deployments, or a clean-server toolchain install. Individual fault-case durations and internal compiler/audit splits were not recorded. Git commit dates mirror the lock timestamp and were not used.

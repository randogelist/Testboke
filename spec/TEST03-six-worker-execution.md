# Test03: six concurrent real Lean workflows

**PASS on authorized Netcup; baseline frozen.** The
[execution report](../reports/test03-execution.json) records 1,337 passing checks
and six completed binary deliveries for `TEST03-RUN-20261126-01`. All six final
compiler 1 processes overlapped for 1.887 seconds. Each worker recorded eleven
FAILs followed by an audited dual PASS, then storage, fresh binary import and
automatic Git publication before its first post-final-FEED STATUS.

The [frozen manifest](../frozen/test03-execution-v1.json) pins runtime provider
`5cb295ab4a32e0bab7da32e9020994b3afb31dbd`, executed consumer
`c73ac5a339d0cae49635eadad7cc52ac0bdd6ad4`, and six result commits/archive hashes.
The current [assignment](../testcase03-execution.json) is disabled. A future run
needs a fresh identity/root and newly pinned assignment; behavior changes require
a new baseline version. The setup assignment and frozen Test02 remain unchanged.

The [timing report](../reports/test03-timings.md) records 406.067199 seconds overall,
including the mandatory 360-second pause, and separates compiler process time
from queue-inclusive delivery stages. Target audits and full finalization used
separate serialized lanes to bound memory. Parent cgroup OOM counters did not
increase during this E2E run. The authenticated publisher verified the stored and
Git archive bytes. Separate coordinator GitHub readback passed
[358 checks](../reports/test03-github-readback.json) of refs, trees, file metadata,
source/manifest bytes and receipt digests.

The [client](../client/test03.py) registers six fresh Leaner identities through
the isolated APIs on localhost19460–19465. Each worker keeps its own existing
`Test_branches_XX` admission commit; execution state lives under
`/opt/spinal-test03/executions/TEST03-RUN-20261126-01/workers/XX`.
Request bodies are persisted before transmission so retries reuse the same
registration and FEED identities.

Six client threads synchronize before each of twelve FEED batches. Every batch
contains exactly 25 lines and three microgoals. Each worker submits six intentionally
wrong patches and six corrective patches. Actual compiler outcomes are retained:
the expected sequence is eleven FAILs followed by one audited dual PASS. An
unexpected early dual PASS fails the testcase without suppressing the manager's
valid lock or relabeling the observed result.

Concurrency is established from the final `compiler_1` receipts. Each receipt
records the actual Lean process start/end, process ID and elapsed time on the
shared Netcup monotonic clock, inside its canonical hash. All six process intervals
must have a positive common intersection. API request overlap alone does not pass
this check. Target audit time is recorded separately and excluded from the compiler
process interval.

After all six final FEEDs have been accepted, every client sends no HTTP request
for **360 seconds**. An internal server barrier waits for all six locks, then
serializes packaging, database storage, fresh binary import and Git publication.
This proceeds without STATUS calls. Each worker must publish before its first
later STATUS arrives, within the registered 600-second deadline.

Each publication creates its own `Test_branches_XX_result_<registration_id>` branch.
The complete package read back from Git must equal the stored archive bytes and
retain the matching lock, source and inventory hashes. The client only uses
RESET_TARGET, FEED and STATUS; it carries no GitHub or publisher credentials.
Final FEED replays and historical STATUS reads must preserve the original attempts,
lock, artifact and commit. This stage does not repeat the Test02 fault suite six times.

`TEST03_E2E_REPORT` records six worker results, compiler intervals, the measured
common overlap, actual compiler outcomes, lock/store/reuse/Git receipts, autonomy
ordering and elapsed times. Full worker reports stay under the run's reports
directory. Tokens, authorization headers and submitted source are excluded from
reports. Artifacts remain UNVERIFIED and ineligible for certified theorem supply.
All Lean and kernel work takes place on authorized Netcup; local and CI compilation
remain prohibited.

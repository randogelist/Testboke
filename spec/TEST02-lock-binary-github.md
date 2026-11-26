# Test02: success_lock, Lean binary and GitHub publication

**Designed, not run.** [The JSON blueprint](TEST02-lock-binary-github.json) requires a new
real-Lean test implementation and an exact adopted provider pin. The current DUMMY
runtime cannot satisfy it. No deployment or provider-pin change follows from this document.

Test02 checks that the binary published on GitHub is exactly the binary produced by
the successful registered compilation, preserved through packaging and the database.
It uses CASE016 on authorized Netcup only, with the candidate Lean 4.33.0/Mathlib pins
verified before registration. Local Lean/Lake/kernel execution and CI compilation remain excluded.

## What the three-way relation means

| Evidence | Required predecessor |
| --- | --- |
| `success_lock: SNAPPED` | Two genuine, distinct compiler jobs passed the same current source, target and environment, including the target/type/axiom audit |
| Binary package `STORED` | Exact selected compiler outputs match the immutable lock; full archive and member readbacks pass |
| GitHub `PUBLISHED` | Stored bytes import successfully in a fresh worker; remote source, binary and manifest match the frozen assignment and API receipt |

These are asynchronous stages. A database or GitHub outage keeps the lock snapped
with downstream work pending or blocked. Recovery continues the same transaction.
The test requires eventual publication under recovery, not simultaneous equality of states.

## Concrete binary check

Both compiler jobs run inside the registered Netcup Docker instance, with separate
fresh target outputs and a pinned dependency cache that excludes the target module.
A zero exit code alone is insufficient: the exact declaration/type must be present,
and `sorryAx` or any unapproved transitive axiom fails the audit.

Before the lock, the manager verifies and durably stages the exact source and
compiler 1 outputs. The lock selects that immutable inventory and retains both
compiler receipts, so container loss can recover without rebuilding. Staging is
not catalog admission. Packaging captures those exact `.olean` files and required companions, source,
dependency lock and evidence in a tar of at most 20 MiB. The package is persisted as
an immutable `UNVERIFIED` artifact; this does not enable certified theorem supply.

A fresh Netcup worker downloads the stored package and compiles a small consumer
that imports the target. Only packaged target binaries and the exact dependency
cache are visible: original target sources, cached target copies and compiler 2's
outputs are excluded. Imported paths and hashes must prove that no target rebuild
or cache substitution supplied the result.

The publisher then creates `test/binary-case016-<registration_id>` from the frozen
Testboke base, adding exactly `Target.lean`, `binary.tar` and `manifest.json` under
the registration's result directory. `binary.tar` must contain the database bytes,
not a pointer or encoded substitute. The API acknowledges publication only after
remote ref, parent, tree and byte readbacks pass. A stored-copy import covers the
GitHub copy only after separate full-byte readbacks prove both archives identical.
Any difference fails even if both copies import successfully. A second fresh import
may add evidence but cannot replace mandatory byte equality.

The decisive equality is:

```text
compiler 1 member hashes = lock member hashes = stored members = GitHub members
SHA256(stored binary.tar) = SHA256(GitHub binary.tar)
```

Independent compiler builds need not be byte-identical. The test follows the chosen
producer's exact bytes; it does not claim reproducible builds. Inner manifests omit
their own hashes; archive hashes live outside the archive, and the Git commit hash
lives in the later API receipt, avoiding circular evidence.

## Execution and failure cases

The Leaner registers, submits the existing twelve 25-line patches with three
microgoals, and reads compiler status. Real exit codes and audit results are
recorded; Test01's simulated eleven-FAIL pattern is not assumed. Intentionally
faulty intermediate candidates are expected to fail compilation or the exact audit.
If both audited checks unexpectedly pass early, the manager must still snap: the
fixture expectation fails and the evidence is retained. Never delay a valid snap
to batch 12 or add a reference-hash gate. The repaired final source must pass both.

Each fault scenario uses a fresh registration and isolated branch/state; recovery
steps within that scenario retain its original identities. Existing verified
results remain untouched. Corruption is injected through test transport/output
fixtures or disposable scenario objects, without editing verified GitHub results
or shared dependency caches. Each fault has an explicit injection stage, so a
previously published run is never retrospectively expected to be unpublished.
The coordinator tests missing/stale compiler evidence, a zero exit with
an invalid target, changed binaries after lock, corrupted storage, incompatible
imports, database/GitHub outages, restarts, conflicting branches, corrupted remote
bytes and a crash after push before acknowledgement. Replays must retain one lock,
one package and one commit. A DUMMY or JSON-only artifact cannot pass Test02.

For autonomy, register a 120-second no-poll interval and a 600-second overall
deadline. After final FEED, the Leaner stops polling for the full interval. A trusted
read-only observer may inspect progress without driving finalization. The first
later STATUS must prove, using durable event sequences, that publication preceded
its arrival. Otherwise autonomy is NOT_ESTABLISHED; later polls cannot repair that
observation. Missing or unverifiable ordering is an obstruction.

Success is `TEST02_REAL_BINARY_E2E_PASS` with all scenario evidence retained.
Production `SUCCESS_SNAP`, certified admission and unconditional supply remain separate.

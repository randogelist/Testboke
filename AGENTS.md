# Testboke instructions

Use [CI_ROUTING.json](CI_ROUTING.json) for new provider work on WSL-Leaner. The native cache on E: holds generated binaries. GitHub artifact uploads and Netcup dispatch are disabled.

This repository is the system project's end-to-end test consumer.

- Keep three microgoals in GPT reasoning. Do not require or submit them as metadata
  in newly created FEED requests. Preserve exact persisted request bodies on replay,
  including any historical microgoal metadata. Frozen cohorts submitted three
  microgoals historically; retain that evidence and their exact executed pins.
  The current Test03 client adjustment is a candidate, not a new verified cohort.
- Test02 baseline `TEST02-REAL-LEAN-BINARY-V1-20261126` is frozen in
  [frozen/test02-v1.json](frozen/test02-v1.json); timing evidence is in
  [reports/test02-timings.md](reports/test02-timings.md). Preserve its exact provider
  pin, executed assignment and published result. Future behavior changes require
  a new baseline version. The current `testcase02.json` disables execution;
  a reviewed replay uses the immutable executed assignment at
  `5672905bf65ae6e1a197a564a4f462dff87ede0c` and the frozen provider pin.
  This freeze records versioned pins; it does not configure GitHub administrative
  branch protection or create a server disk snapshot.
- Read the selected assignment (`testcase.json`, `testcase02.json` or
  `testcase03.json` or `testcase03-execution.json`), its exact `provider_commit`, the provider entrypoints and
  current patch notes before changing or running the test.
- Test03 uses `TEST03_PARALLEL_SETUP_V1` and
  [client/test03_setup.py](client/test03_setup.py). Its recorded status is
  `SETUP_READY`: [retained Netcup evidence](reports/test03-setup.json) establishes
  six ARMED workers and 136 passing readiness/registration checks.
  The retained setup allowed RESET_TARGET and STATUS. Current setup, execution and FEED are disabled.
  Never interpret registration readiness as concurrent proof compilation.
- `main` contains test definitions and retained evidence. Result branches use
  `test/case016-<registration_id>` for Test01 or
  `test/binary-case016-<registration_id>` for Test02, and are created automatically by the API's
  publisher; do not manually publish a result as if the API produced it.
- Test03 admission branches are `Test_branches_01` through `Test_branches_06`,
  each pinned separately in `testcase03.json`. They contain admission definitions,
  not completed results. Reserved future result names are
  `Test_branches_XX_result_<registration_id>`; setup creates no result publication.
- New provider work targets the private WSL2 distribution Leaner on E:. If the runner is unavailable, the work stays pending. Netcup dispatch and fallback are retired. This routing change does not authorize Lean, Lake or kernel execution. Historical Test02 and Test03 assignments retain their recorded source and runtime pins.
- The end-to-end Leaner clients use only public API registration, FEED and STATUS;
  the Test03 setup client uses registration and STATUS only. These clients
  never access GitHub, root-administration or internal publisher routes and never
  carry GitHub or publisher credentials.
- Preserve source/fence/attempt bindings. Require both compiler PASS results,
  one durable success_lock, stored artifact integrity and a verified publication
  receipt before reporting a proof-delivery test complete. Test03 setup completion
  instead requires six distinct ARMED registrations, fresh matching compiler
  readiness and zero FEED requests, attempts, locks, binaries and publications.
- Keep dummy evidence distinct from certified Lean proofs and unconditional
  supply. Do not use an `_unconditional` output branch for this testcase.
- Credentials belong in host token files. Reports may contain source hashes,
  generated identities, compiler tails and publication metadata, but no tokens
  or authorization headers.

- The separately authorized Test03 execution stage uses `TEST03_PARALLEL_EXECUTION_V1`
  and `testcase03-execution.json`. Its recorded PASS is frozen as
  [TEST03-SIX-WORKER-BINARY-V1-20261126](frozen/test03-execution-v1.json), with
  [execution evidence](reports/test03-execution.json) and
  [timings](reports/test03-timings.md). Preserve runtime provider
  `5cb295ab4a32e0bab7da32e9020994b3afb31dbd` and executed consumer
  `c73ac5a339d0cae49635eadad7cc52ac0bdd6ad4` separately from later documentation heads.
  The current assignment disables execution. Future execution uses a fresh run
  identity/root and a newly pinned assignment; behavioral changes require a new
  baseline version. Never overwrite the six published results. Preserve setup receipts and
  frozen Test02. Require actual six-process timing overlap and all six verified
  lock, stored binary, fresh import and Git publication chains before PASS.
  The execution client uses a registered 360-second no-poll interval; internal
  publisher readiness observations do not trigger public STATUS events.

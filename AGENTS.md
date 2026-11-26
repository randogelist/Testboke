# Testboke instructions

This repository is the system project's end-to-end test consumer.

- Read the selected `testcase.json` or `testcase02.json`, its exact `provider_commit`, the provider entrypoints
  and current patch notes before changing or running the test.
- `main` contains test definitions and retained evidence. Result branches use
  `test/case016-<registration_id>` for Test01 or
  `test/binary-case016-<registration_id>` for Test02, and are created automatically by the API's
  publisher; do not manually publish a result as if the API produced it.
- All Lean/Lake/kernel execution is restricted to authorized Netcup. Local work
  is reading, preparation and static validation. This first testcase uses no
  Lean execution: compiler checks are explicit simulations. Test02 requires genuine
  Netcup Docker compilation and binary import with its own exact runtime pin.
- The Leaner client uses only the public API registration, FEED and STATUS
  operations. It never accesses GitHub, root-administration or internal publisher
  routes. It never carries GitHub or publisher credentials.
- Preserve source/fence/attempt bindings. Require both compiler PASS results,
  one durable success_lock, stored artifact integrity and a verified publication
  receipt before reporting this test complete.
- Keep dummy evidence distinct from certified Lean proofs and unconditional
  supply. Do not use an `_unconditional` output branch for this testcase.
- Credentials belong in host token files. Reports may contain source hashes,
  generated identities, compiler tails and publication metadata, but no tokens
  or authorization headers.

# Testboke

End-to-end test repository for the system prototype.

The test registers a GPT Leaner, submits twelve 25-line Lean fixture batches, observes compiler states through the API, and expects automatic publication to a new `test/case016-<registration-id>` branch after both compiler checks pass and the locked snapshot is stored.

This initial test uses the explicit DUMMY compiler profile. API transport, persistent storage and GitHub publication are real; no Lean proof certification is claimed.

Setup and the first publication run are in progress.

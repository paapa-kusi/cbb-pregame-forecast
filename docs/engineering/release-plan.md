# Release and engineering plan

1. Audit the tracked tree and reachable history for paths, secrets, restricted data, and licensing risks. Preserve evidence and fail closed on publication.
2. Prepare the portable CLI, README, license, and reviewed CI. Re-run tests and validate Actions locally before the first public push.
3. Push the approved repository only, verify remote CI, then enable and verify Pages. Save the release commit, run, and responsive browser evidence.
4. Research complexity, resource costs, and market data before changing the algorithms. Publish results only on the same game IDs with verified timing and rights.

## Rulings

- Release work uses the dedicated publish worktree at verified base `6ed62d5`. Keep the previous local development refs. Publish a single-root snapshot whose tree matches the sanitized and reviewed release tree. Verify the public ref has one reachable commit before the first push.
- Public publication is authorized for a single repository. Datasets and local SQLite evidence remain outside Git.
- Portability, CI, documentation, and research can run in isolated contexts. The release owner alone integrates changes and performs remote writes.
- A source's public availability does not establish reuse rights, coverage, or quote timing.

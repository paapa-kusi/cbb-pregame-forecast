# Scouting evaluation and consolidation

Base `65eb8a7b8490fc8136146a6380afe993dcfc151e`. Original checkouts and all frozen evidence stay in place.

| Task | Ownership | Acceptance |
| --- | --- | --- |
| 1. Source and rights audit | Research specialist, no data downloads | Full-season coverage, close timestamp and public reuse terms supported by primary sources, or precise blocker |
| 2. Consolidate interfaces and evidence | Implementer owns CLI, archive and compatibility | Existing command outputs and cutoff/receipt digests preserved, legacy stores stay readable, one forward entry point |
| 3. Build chronological evaluator | Implementer owns new evaluation and tests | Identical game IDs, frozen season split, strict availability, train-only fitting, paired metrics, explicit absent-market and calibration states |
| 4. Improve local showcase | Implementer owns showcase and UX audit | Responsive offline pages, empty and error states, screenshots and accessibility results where tools are available |
| 5. Reproducibility and CI | Implementer owns workflows and dependency configuration | Local workflow validation where available, lint/types/test/coverage/eval/browser gates, staged deployment |
| 6. Defensive validation | Independent review, then owners fix | Bounded generated inputs, UTC and availability invariants, corrections and retry behavior, per-finding regressions |
| 7. Integration and broad review | Coordinator and fresh reviewer | Frozen goldens pass, measurements reproduced, final docs and local main, one eligible real run at most |

## Interface preflight

| Tasks | Shared interface | Ruling |
| --- | --- | --- |
| 1 / 3 | Market schema | Ruling: source-neutral adapter with timestamped snapshots and closing prices reserved for evaluation. Missing clear rights blocks only real data use. |
| 2 / 3 | Forecast interface | Ruling: legacy paths stay compatible and evaluation uses an explicit new command. Retroactive policy changes would invalidate evidence. |
| 2 / 4 | Showcase data | Ruling: preserve old golden snapshots and keep real claims tied to settlement state. |
| 3 / 5 | Fixture and eval gate | Ruling: stable synthetic CI regression and separately labeled authorized real evaluation. |
| 4 / 5 | Browser harness | Ruling: UX task owns fixtures and CI calls it. |
| 6 / 7 | Release evidence | Ruling: fix evidenced regressions before final review. Unmeasured claims stay out of the release. |

No remote, push, publish, shared merge, historical writes, parallel collector or unapproved data. Record every real-run precondition before starting it.

# Handoff

## Reproduce

| Command | Observed result |
| --- | --- |
| `python3 -m unittest discover -s tests -v` | Baseline passed 1 test. Before implementation the 4 new acceptance tests errored on the placeholder CLI or missing module. Final run passed all 6 tests. |
| `python3 app.py brief` | Exit 0. McNeese form 1–1 from `syn-m2-pre` and `syn-m1`. Conference 1–0 from `syn-m1`. Clemson form 1–0 from `syn-c1` and conference `no_evidence`. The CLI test verifies byte-identical output on two runs. |
| `python3 app.py compare` | Exit 0. Exact source selection matched 4/4 labels for the point-in-time query and 2/4 for the whole-day baseline. The baseline selects the post-tip revision for McNeese and admits ambiguous availability for Clemson. |
| `python3 app.py brief --before 2025-03-01T00:00:00Z` | Exit 0. All six summaries return `no_evidence`, with empty source IDs and null win/loss counts. |
| `python3 app.py brief --before 2025-03-20` | Exit 2, empty stdout, and an error requiring a UTC timestamp with seconds and a Z suffix. The suite also verifies exit 2 for a post-tip cutoff. |
| `git diff --check` | Exit 0. |

Verified locally with Python 3.11.0 and SQLite 3.38.4. The baseline CLI command `python3 app.py` printed `Workbench project`.

## Artifacts and review

- `app.py` exposes the briefing and comparison. `briefing.py` contains the typed evidence query and aggregation.
- `fixtures/mcneese-clemson.json` contains eight hand-authored fictional revisions and four source-selection labels. The matchup and scheduled cutoff come from the task. The official page references were supplied as context. No page contents were ingested and data rights and exact publication times remain unverified.
- `tests/test_briefing.py` checks the source ID at the strict boundary, later same-day revisions, ambiguous dates and timezone-free timestamps, tied latest revisions, fractional seconds, empty evidence, invalid requests, and reproducibility. The review caught a potential fallback to stale evidence when a known-available revision had ambiguous completion. The query now ranks by availability before checking completion, and the regression test covers that order.
- Real-world validation is pending. First, verify reuse permission and an auditable UTC first-availability timestamp for one historical game record from its publisher. If verified, the smallest next improvement is to add that record and a before/at/after acceptance case while retaining this fixture for regression testing.

## Paired counterfactual regression

- `python3 -B -m unittest discover -s tests -v` passed 6 tests before the change and 7 after it on Python 3.11.0 and SQLite 3.38.4. The new test in `tests/test_briefing.py` loads the synthetic fixture and supplies each variant as JSON to the fixture loader while calling `app.main(["brief"])`. Changing the scores on `syn-m2-tip` and `syn-m2-post` from wins to losses left stdout identical. Adding the March 18 pre-tip game selected `syn-m3`, `syn-m2-pre`, and `syn-m1` in that order in both McNeese form and evidence.
- The targeted suite selection `discover -s tests -k counterfactual_pair -v` failed as expected in two separate Python processes with in-memory SQL mutations. Allowing `available_at <= ?` failed the first subtest. Excluding game `m3` failed the second.
- `python3 -B app.py brief`, `python3 -B app.py compare`, and `python3 -B app.py brief --before 2025-03-01T00:00:00Z` all exited 0 and reproduced the results above.

### Review verification

- Opus relayed the test scout's valid fixture substitution path. `load_fixture` reads `briefing.FIXTURE` on each call. Rebinding `briefing.fixture_store` after importing `app` would miss the binding in `app`. Subprocess CLI tests cannot see either in-process patch, and `test_app.py` only checks callability. The query uses strict cutoffs for availability and completion. `syn-m2-tip` was available exactly at tipoff, and `syn-m2-post` was available later. Both represent revisions to an earlier completed game. Opus correctly rejected the scout's proposed ordering because the query sorts by completion time descending.
- The evidence scout correctly identified the missing non-conference assertions in the empty-evidence test. The early-cutoff CLI run directly confirmed the documented result for all six summaries. The previous suite had repeatability checks and no paired counterfactual. The fixture JSON has no explicit synthetic field. The README and handoff identify the fixture as synthetic, the IDs use `syn-`, and both CLI reports carry `"fixture": "synthetic"`. The operating rule requires labeling and does not prescribe a JSON field.
- The supplied Neon section was empty. There were no Neon claims to verify. Fixture results are local measurements. Publisher reuse rights, exact first-availability timestamps, and real-data performance remain unverified.

### Résumé bullet

- Added a paired regression through a Python scouting CLI that verifies changing a synthetic game from a win to a loss after tipoff leaves the pregame brief byte-identical and adding a valid pre-tip game changes the selected evidence.

### Follow-up verification

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` passed all 7 tests before and after extending the existing paired regression, on Python 3.11.0 and SQLite 3.38.4. Both variants call `app.main(["brief"])` with synthetic JSON supplied at the fixture-read boundary. At the 19:15 UTC cutoff, the 80–50 and 40–50 outcomes for `syn-m4`, completed at 21:00 UTC and available at 21:05 UTC, each produce stdout identical to the original fixture. Adding the March 18 pre-tip game produces the exact ordered McNeese form and evidence IDs `syn-m3`, `syn-m2-pre`, `syn-m1`.
- Three in-memory mutations verified failure behavior. Admitting `m4` through both cutoff predicates failed the post-tip game subtest. Excluding `m3` failed the pre-tip inclusion subtest. Making availability inclusive failed both the revision subtest and the pre-tip exact-selection assertion because `syn-m2-tip` displaced `syn-m2-pre`.
- `python3 -B app.py brief`, `python3 -B app.py compare`, and `python3 -B app.py brief --before 2025-03-01T00:00:00Z` exited 0. The default brief selected `syn-m2-pre`, `syn-m1`, and `syn-c1`. Comparison reproduced 4/4 versus 2/4, and all six early-cutoff summaries returned `no_evidence`.

### Follow-up review findings

- Opus verified that the paired test already used the public CLI handler. The evidence scout correctly identified that the original score changes were revisions to a March 15 game and that the fixture contained no games completed after tipoff. The added subtest covers that gap and retains the revision case. Opus also correctly narrowed the filter claim. For normalized timestamps, completion no later than availability and availability strictly before cutoff already imply completion strictly before cutoff, so that third predicate cannot independently exclude an otherwise eligible row.
- The test scout correctly distinguished malformed availability from malformed completion. A local probe selected the older valid revision when the newer revision had unreadable availability, and returned no evidence when the newer revision ranked first but had unreadable completion. The existing uncertain-revision test covers malformed completion and ties. Clemson's `c2` has only ambiguous availability and its expected selection is abstention. Opus's null-timestamp concern also holds. The row conversion raises `TypeError`, which the briefing path would propagate for a null game timestamp.
- The supplied Neon heading contained no findings. The intent of the older-revision fallback remains uncertain, and real-data rights, timestamps and performance remain unverified. The next scoped check is to decide whether malformed availability should allow an older revision and capture that decision in a dedicated regression.

## Interview explanation

I built a Python and SQLite briefing that recreates what evidence was available at a given pregame cutoff. A historical game can receive a correction on tipoff day, so the query checks the revision's availability timestamp before picking a version and computing either record. The source IDs expose each selection, and an empty sample returns an explicit no-evidence result. In the four labeled synthetic cases, the timestamp-aware query matched all four labels. A baseline that admitted the entire game day matched two, missing the post-tip revision boundary and the ambiguous availability case.

## Pregame Ledger showcase and integrity checks

- `showcase/index.html` is the entry point, with plain local CSS/JS and no third-party runtime. `showcase/build.py` captures three cutoff snapshots and the baseline comparison from the Python CLI. `showcase/data.js` is generated; `--check` reproduces it byte-for-byte.
- `briefing.py` rejects blank, whitespace-only, null and numeric source IDs during ingestion; SQLite preserves input types for the source ID constraint and rejects noncanonical direct timestamps. Invalid fixture times still normalize to unknown instead of becoming eligible. Two new tests were red (11 assertions failed) before this fix and green afterward.
- Verified locally: `python3 -B -m unittest discover -s tests -q` passed 9 tests; `node --test showcase/test.mjs` passed 3 controller tests (cutoff response including the empty state, source focus, missing data); `node --check showcase/app.js`, `python3 -B showcase/build.py --check` and `git diff --check` passed. Controller tests use a small DOM stub, not a browser rendering or assistive-technology audit.
- Showcase evidence is still synthetic. No real game record, remote deployment, or independent production audit was added.

## Official-source Field Notes

- Used official Clemson, Le Moyne, ACC, and McNeese Athletics pages to manually normalize public facts. Added 19 actual 2026–27 finals, a combined 44-entry schedule capture, and dated pregame record evidence plus a separately identified official outcome for the 2025 matchup. No bulk feed ingestion, publication license, current live feed, or exact historical revision timestamps are claimed.
- Run `python3 -B app.py field` for auditable snapshot data and `python3 -B app.py backtest` for all 13 scored holdouts with source and feature IDs. The same-date holdout and future rows are always excluded as features. MAE in points: zero 13.77, expanding earlier-game mean 17.17, last-three mean 20.44; the simple baseline performed best here. No generalization claimed.
- The existing `showcase/index.html` now displays and filters the real schedule, labels staleness, links each game to its publisher, and keeps the synthetic experiment separate. See `data/README.md` for a repeatable manual refresh; `--capture` validates a new file before the browser build. No auto-fetch or servicing credentials.
- Verified `python3 -B -m unittest discover -s tests -q` (12 tests), `node --test showcase/*.mjs` (5 controller tests using a DOM stub), both browser rebuild `--check` commands, and `git diff --check`. No visual or assistive-technology browser audit performed in this pass.

## Evidence time machine and private historical pilot

- Browser: same offline `showcase/index.html`; new official archive controls have default postponement and five date states. Browser-facing data contains three curated primary links and aggregate pilot MAE, not raw provider rows. JSON build check: `python3 -B showcase/build_archive.py --check`.
- CLI: `archive --before-day-et 2021-02-24`; `historical --csv private-data/cbbd-season-2025-capped.csv --test-from 2024-12-15`; prospective `capture` and `observed` as documented in `data/README.md`. Downloaded private CBBD cap hit at 3,000; five purposive primary checks agreed. 795 paired historical forecasts; MAE 13.708/12.774/11.410 points. No claim of live data, completed-season coverage or prediction quality beyond this pilot.
- Unit and controller checks: `python3 -B -m unittest discover -s tests -q` and `node --test showcase/*.mjs`, plus all three build checks and `git diff --check`. Append-only tests cover A→B→A, exact exclusive retrieval boundary, immutable same-time receipt, conflicting and stale evidence, unknown/passed tip, atomic batch rollback, and ordered strict historical day.

## Frozen prospective forecasts

`issue`, `settle`, and `paired` exercise the write-once forecast workflow through the existing CLI and SQLite ledger. Timing and explicit source-status constraints protect against post-tip issuance, rescheduled-game leakage, selective scoring and silent score corrections. Independent local fixture tests exercise exact boundary, append-only rows, successful paired scores, A→B→A schedule voiding, conflicting finals and late correction quarantine. No real prospective forecast trial or scheduled provider polling is active.

## Offline scouting story integration

Candidate base `89b8ef690ebeb2cab37a73cb4931bdaa20cb9cb9`. Integration ran in an isolated worktree, detached at the verified base before import. Both worker commits have that exact parent. Imports used local `git restore --source=<worker SHA> --worktree -- <named paths>`.

- Adapter worker Claude Sonnet 5.5 (`8f9e59ba-80fe-428f-9f92-6e2df0c4d052`) → integration → `6092f9b648fb6a9e58c1321ee25d3c589cacf9f2` files `app.py`, `cohort.py`, `tests/test_cohort.py`, `tests/test_scouting_story.py`, `showcase/build_scouting_story.py`, and `showcase/scouting-story-data.js`. The CLI diff is +32/−1 and all six cohort subcommands require explicit `--db`. Verified SHA-256 values before and after import are `c8eee3156a96bc1bf728ee6b4bdc0b84763899c2ff0f9397178d98cc4e1c5393` for `cohort.py` and `986da9f74971d7b742afa2cfbabc2e700ff693589c71837490a40c0f106b4e88` for `tests/test_cohort.py`. The first adapter attempt (`bdcd262e-077c-42ec-99f2-e3976fd430e4`) stopped at the dependency check, per the coordinator.
- Test-only predecessor (`40794e8b-3bff-4baa-9161-56e60f94fbb7`) → page owner Codex GPT-6.2 Sol (`1727e1b3-c395-45c6-abf6-55fcd6f1952a`) → integration → `20397556b21ada20baab40d1f6ada660bede1da0` files `showcase/scouting-story.html`, `showcase/scouting-story.css`, `showcase/scouting-story.js`, and `showcase/test-scouting-story.mjs`. Coordinator supplied the predecessor's expected red `ENOENT` for the missing page. Integrated controller tests and the actual-adapter VM check passed.
- Coordinator supplied the source mapping provenance as Antigravity, requested Neon (`d69b0fc4-b3e1-4c11-90d1-58675b014bfb`), with the executed model unreported. The code mapper was Claude Sonnet (`121f5097-a863-477f-8f90-40f7300fd5ba`).

| Command | Integration result |
| --- | --- |
| `python3 -B -m unittest discover -s tests -v` | 25 passed on base, 48 passed after import |
| `node --test showcase/*.mjs` | 6 passed on base, 8 passed after import |
| `python3 -B showcase/build.py --check` | Exit 0 |
| `python3 -B showcase/build_field.py --check` | Exit 0 |
| `python3 -B showcase/build_archive.py --check` | Exit 0 |
| `python3 -B showcase/build_scouting_story.py --check` | Exit 0, fixture output reproduced |
| `git diff --check`, `git diff --cached --check`, `git diff HEAD^ HEAD --check` | Whitespace gates for working, staged and committed diffs |

Local runtime was Python 3.11.0, SQLite 3.38.4 and Node v23.6.1. An inline `node --input-type=module` check loaded the actual data and controller in page order with a DOM stub. It rendered 50 declared, 49 locked, 1 skipped, 47 scored, 1 voided, and 1 requiring review. Paired candidate and baseline MAE rounded to 2.00 and 3.00 points over the same 47 synthetic games. Nine frozen receipts appeared in the lock and the final receipt appeared in settlement. Browser smoke belongs to the fresh verifier.

The page opens locally at `showcase/scouting-story.html`. The supplied manual pilot had 10.88 candidate and 8.88 baseline MAE points across the same three settled games, with lower error for the baseline. Integration used the supplied aggregate and did not inspect the frozen ledger. The historical archive shows both teams at 27–6 pregame and McNeese's 69–67 final. Its dated citations support those facts, with exact UTC revision availability and sealed forecast evidence unverified. The share-safe sources are the [Clemson Athletics pregame guide](https://clemsontigers.com/news/2025/03/17/gamedayguide-2425-ncaa-r1), [McNeese Athletics pregame preview](https://mcneesesports.com/news/2025/3/19/mens-basketball-mcneese-ready-for-business-against-clemson-in-ncaa-1st-round.aspx), and [McNeese Athletics official box score](https://mcneesesports.com/sports/mens-basketball/stats/2024-25/clemson-university/boxscore/13117). These existing citations were reviewed offline. The story reports signed margin estimates and paired errors in points. The synthetic fixture and three-game pilot provide insufficient evidence of predictive skill.

Walkthrough: Open the page, read the archived records and final, then expand the synthetic lock receipts and compare their times with tipoff and the final receipt. Follow the synthetic funnel through to paired MAE and read the supplied pilot result separately.

Résumé bullet: Integrated a deterministic Python and SQLite fixture adapter with an offline basketball scouting story that traces frozen pregame inputs, settlement and paired margin error.

Next step: Fresh verifier checks the local candidate and opens the offline page for browser smoke. For later prospective evidence, target 50 future eligible locks spanning at least 14 days through the existing authorized workflow, with one lock per game and no duplicate runs.

## Basketball P0: unverified real game fails closed

Parent `1c09b6ffd6e4436d1ea61484a5f7c54f12852cc7` (exact, detached then local branch `t3/scouting-p0-fail-closed-impl`; the T3 worktree started at `16a769a`). Owned files: `showcase/scouting-story.html`, `showcase/scouting-story.css`, `showcase/test-scouting-story.mjs`, this note. JS, data, cohort, engine, ledger and DB untouched.

- Behavior: static, always-visible "Real forecast evidence unavailable" block (`#real-forecast-status`) naming the missing independently checked original pre-tip lock, identified game and official final. No enable path, no runtime packet ingestion, no verification. Synthetic replay unchanged.
- Test `unverified real game fails closed` loads the actual data bundle in a Node VM, then injects a test-only SYNTHETIC packet (identity, home/away, original lock, output, tip, final, receipt digests, attestation) as five scenarios: relabelled synthetic with recomputed SHA-256, missing original lock, mismatched matchup ID, mismatched official final, missing packet. Each asserts the static status is present and unhidden, the script leaves it untouched, no packet values appear anywhere, and the synthetic replay still renders. The checksum is never treated as time or authenticity proof.
- Red (before markup): `node --test --test-name-pattern='unverified real game fails closed' showcase/test-scouting-story.mjs` exit 1, `AssertionError [ERR_ASSERTION]: static real-forecast status markup exists` (`actual: null, expected: true`). An earlier run failed on a missing `createHash` import in my test; fixed before the recorded red.
- Green: same command exit 0, 1 pass. Full: Python unittest 48 OK (Python 3.13.5); `node --test showcase/*.mjs` 9 pass, 0 fail (Node v23.6.1); four builders `--check` each exit 0; `git diff --check` exit 0.
- Limitation: the test checks static markup text and a DOM stub, not a real browser. Planned: an independent browser reviewer opens `showcase/scouting-story.html` offline. Real forecast evidence remains unavailable; no real values are claimed.

### P0 remediation after independent review

Prior commit `5995f04aeebf061b6be07b32a6d0a7f5bb4f0c6c`. Independent review task `7d21dfe1-61df-405c-b1ed-187cdd1bb723` (coordinator-reported) reproduced the red, passed the full gate and browser smoke, and requested fixes: the status copy implied the archived final was unavailable, and the test's packet checks were weak. Remediation (new child commit, same owned files):

- Test first: expected copy strengthened (archive documents the matchup and official final; verified original pre-tip lock tied to a settled pilot game unavailable; a pilot card needs a stable matchup and official final; checksum records integrity only, contemporaneous evidence establishes lock timing; no sentence calling the final unavailable). Added sentinels `other-matchup`, `Synthetic Away`, `Synthetic Home`, margin `+23`, score `90` as whole-token regexes, and each scenario's full render must equal the absent-packet render. Red: exit 1, `The input did not match the regular expression /archive[^.]*documents[^.]*McNeese[^.]*Clemson[^.]*official final/i` (old copy).
- Copy revised in static `#real-forecast-status` only; still no ingestion, no script change.
- Green: focused test exit 0; full gate rerun (see commit message and coordinator report). Browser smoke still belongs to the fresh reviewer.

## Basketball outcome card (local, standalone)

Base `1ffe26b5b4f9e15362587b85c42a24c576275588` verified before edits (branch `t3/basketball-outcome-showcase`, reset from `16a769a`, clean). Only `showcase/basketball-outcome.html` and this note changed; no data files, raw feed, CSV, ledger, DB path, network, server or remote used.

- Page: one pilot game (Memphis at Baylor, Dec 5 2026, final 90–76, +14) with evidence timeline, candidate (error 7.625536) vs frozen baseline (4.625536), a genuine candidate loss, unavailable feature rationale, a labelled postgame note, December cohort status (0 scored, no MAE), and a separate retrospective 2025 comparison (795 held-out, 11.409598 vs 11.089769, delta +0.319829) with the Kentucky–Florida example. Values are coordinator-supplied derived figures from sole GPT local runner `ff63aae0-4357-4ec9-849f-a34bef97c1c7`; not independently re-measured here.
- Checks: stdlib HTML parse/tag-balance, no external resource references (no script/link/img/src), arithmetic recomputation of errors, signed margin, 56h07m13s lock margin and pilot MAE gap, `git diff --check`. No browser smoke; reviewer should open the file offline.
- Local runner reproduction: from this worktree run `python3 -B results_pass_audit.py pilot`, `python3 -B results_pass_audit.py cohort`, or `python3 -B results_pass_audit.py retrospective` on the authorized Mac. The sole runner reported exit 0 for each lane. This is a byte-for-byte copy of the reviewed audit script, and the approved inputs stay at their original local paths.
- Caveats: no verified wall-clock tip or independent lock timestamp; lock-time ordering rests on local clock; the retrospective dates do not establish historical publication readiness; three scored games are not evidence of skill.
- Independent review task `8c2a3731-5a58-4dea-9e9d-30d477d8bea8` passed the static offline, provenance, arithmetic and strictly prior-day method checks on `c065c4c`. The follow-up makes the résumé line explicitly retrospective and places the reviewed script alongside the card. The coordinator verified the script bytes and checked imports and argument dispatch without executing an audit lane.

## Next-event receipt replay

Implementation in [next_event_receipt.py](../../next_event_receipt.py) and [tests/test_next_event_receipt.py](../../tests/test_next_event_receipt.py) in an isolated worktree. The worktree started clean at `16a769a`. It was switched to detached HEAD at the requested exact base `e931754a4dc2b07a38d7b610983af2f004c46752` and verified clean before edits. [W1–W7 decisions and source scope](../../NEXT_EVENT_DECISIONS.md) accompany the slice.

Acceptance is one frozen pair from exactly the same eligible fixture inputs, with a separately adjudicated score only after matching registered fixture finals and an immutable withheld decision for sparse history.

### Test evidence

- Red before module creation. `python3 -B -m unittest discover -s tests -p test_next_event_receipt.py -v` exited 1 with `ModuleNotFoundError: No module named 'next_event_receipt'` and `FAILED (errors=1)`.
- Initial green on the focused command with 14 tests. The complete `python3 -B -m unittest discover -s tests -v` passed 62 tests and emitted unclosed SQLite connection `ResourceWarning` messages. The focused run emitted none. `node --test showcase/*.mjs` passed 9 tests.
- Snapshot checks exited 0 for `python3 -B showcase/build.py --check`, `python3 -B showcase/build_field.py --check`, `python3 -B showcase/build_archive.py --check` and `python3 -B showcase/build_scouting_story.py --check`.

### Measured fixture output

`python3 -B next_event_receipt.py --replay` produces one canonical JSON line. Projection measured after review remediation, with points in home-minus-away orientation.

```json
{"absolute_errors": {"incumbent": 2.0, "rolling": 0.2937599999999998}, "actual_margin": 5, "actual_tip_utc": null, "adjudicated_at": "2026-12-06T22:00:00Z", "locked_at": "2026-12-06T18:00:00Z", "mode": "synthetic_fixture_replay", "predictions": {"incumbent": 7.0, "rolling": 4.70624}, "scheduled_tip_utc": "2026-12-06T19:00:00Z", "sha256": {"lock": "accd0c704d5ab76189d0ede373f8db69a50e1f265b8e7ed5c9eef1317d0e3fbb", "settlement": "526ea92d630fb68488b2a6ef61f3cf4478a977452aeea7498eb7e2c40530c0fe", "withheld": "fbb77d60ef8f3506dd2e7a88efaae7cfc112760ca740a9eae2561438fe100f8d"}, "status": "scored_fixture", "withheld_reason": "sparse_history"}
```

Both synthetic publishers reported 79–74. Both models used ten earlier-game versions, five games per target team. The sparse case removes one home-team game. With the neutral edge zero, the incumbent's estimate is `(10 - (-4)) / 2`. The rolling estimate is `(10 - (-4)) / 2 * (1 - 0.8 ** 5) = 4.70624` because each team repeatedly plays its own initially zero-rated opponent. With an actual margin of +5, the absolute rolling error is 0.29376 points before floating-point formatting.

### Workflow and review

- `.omp/skills/plan-test-build/SKILL.md` put the acceptance test and documented red before implementation.
- `.omp/skills/source-evidence-gate/SKILL.md` kept the historical evidence and synthetic acceptance separate, and drove the exclusive availability test and post-lock revision quarantine.
- `.omp/skills/independent-review/SKILL.md` gives the fresh reviewer a read-only command and a falsification question. The first independent review reproduced the archive and replay byte-for-byte and found settlement issues, addressed below.

Fresh reviewer command from this worktree:

```sh
git status --short && git diff HEAD^ HEAD --check && git diff HEAD^ HEAD &&
python3 -B -m unittest discover -s tests -p test_next_event_receipt.py -v &&
python3 -B next_event_receipt.py --replay
```

Review target: Can either recipe see an ineligible input, or can a revised snapshot, a disputed event or a single issuer produce paired errors? The in-memory database models append-only semantics during the replay. Its triggers and content digests assume control of the local process and SQLite schema. The fixed local replay clock and null actual tip limit the timing claim to fixture ordering.

Next evidence target is 50 eligible future locks over at least 14 days, with the cohort, recipes, eligibility, source rules and cutoff predeclared and frozen before its first lock.

### Independent review remediation

The coordinator reported that independent review reproduced the replay and archive byte-for-byte at `ba1b0e70deb5f48e1d522ff7f54d21c61767e0fd`. It found a blocking settlement flaw and called for clearer snapshot revision evidence and actual-tip corroboration. Re-review of the follow-up is pending.

The new acceptance cases ran before implementation with `python3 -B -m unittest discover -s tests -p test_next_event_receipt.py -q` and exited 1. Verbatim diagnostics from the red:

```text
IndexError: list index out of range
AssertionError: Tuples differ: ('scored_fixture', None) != ('pending', 'conflicting_finals')
AssertionError: Tuples differ: ('scored_fixture', None) != ('pending', 'conflicting_finals')
AssertionError: '2026-12-06T18:30:00Z' != None
AssertionError: 'scored_fixture' != 'already_scored'
FAILED (failures=4, errors=1)
```

The second 81–74 consensus and a disagreement that converged before the first assessment now both stay pending as `conflicting_finals`. The first 79–74 settlement is still readable unchanged. An unchanged re-adjudication returns `already_scored` with the original settlement digest and no paired errors. A backdated revision identifies the incoming and removed frozen versions with their SHA-256 values. Actual UTC is corroborated only when both distinct current issuers report the same value. All observed official version documents and digests remain available in the adjudication, including a later-withdrawn at-or-before-lock report that blocks scoring.

The focused suite passed 20 tests and the full suite passed 68 with the existing SQLite connection warnings. Node passed 9 tests and all four snapshot checks exited 0. The measured replay projection above reflects the current settlement digest. Predictions, actual fixture margin, errors, lock and withheld digests reproduced. Re-run the reviewer command above and inspect both correction scenarios plus the single-issuer actual-tip case.

## Separate prospective paired cohort · December 6, 2026

The selected base was `b2833688de53083744bf46ea2d3d08b65d269df7`. The lock producer was committed before declaration at `324569486e88e12f08dc3462919fa07c35996b66`. Its source SHA-256 is `f6c94903e43872a0c760fc67c9eeb96410de39ae402caa379d781eda10abb2d9`. Use the dedicated worktree that contains this handoff.

The immutable slate covers December 6 at 09:00 UTC through December 24 at 00:00 UTC, exclusive. It contains all identifiable, confirmed regular-season scheduled games in that interval in the authorized CBBD capture with both conference labels. Those labels are a Division I proxy. The declared slate spans 17.27 elapsed days. A separately declared matchup can overlap an earlier cohort. The denominators and results stay separate.

| Measured live checkpoint | Result |
| --- | ---: |
| Declaration at 07:57:46 UTC | 527 scheduled members |
| Source exclusions before declaration | 121 missing conference proxy, 152 unconfirmed tips |
| Lock batch at 07:57:50 UTC | 89 paired locks |
| Within the lock horizon but withheld | 2 sparse histories |
| Beyond the lock horizon | 436 |
| Pending / scored | 89 / 0 |
| Earliest-to-latest locked tip | 2.4167 elapsed days |

The target remains at least 50 eligible paired locks spanning at least 14 elapsed days. The current batch clears the count and falls short on elapsed days. The earliest possible tip that can complete the span is December 20 at 17:00 UTC. The candidate is a prediction of signed home margin in points. No live error estimate is available.

### One safe derived receipt

- Game `373077`, Vermont at Florida. Captured tip `2026-12-06T17:00:00Z`. System UTC lock `2026-12-06T07:57:50Z`. The actual tip is unverified at this checkpoint.
- Incumbent +14.074464 and rolling +16.344716, rounded to six decimals. Both used the same 1,418 prior eligible finals.
- Capture observed `2026-12-03T08:55:43Z`. SHA-256 `36bb953ecb686007c4fcd9a8daba41b2f19b1ef51da4f9a804670c899f045dd1`. The 72-hour window closes at `2026-12-06T08:55:43Z`, exclusive. Observation time was documented for the approved CBBD Games exporter capture in the upgrade worktree’s `docs/COHORT-PROGRESS.md`. The observation attests to what the capped snapshot reported. Original publication times and later revisions have separate evidence requirements.
- Protocol `4494b46b7f01f65cf7f66e1aa3bb4817361b2c474997c969070d2c693dbcbb19`. Config `c9e80d54112659ac70d2e1bf2cdb1535fa9aa8a319c11133fbbcf118d849bd91`. Frozen receipt `3850ba3d9e607b443ec90457c1d57454ada69ce09227d52df708dc76d5b2626c`. Receipt set `261bd48f21a0f42c005e8e86c00418b69cd551a67e37b10fef5f5a8d792e556d`.
- Frozen history SHA-256 `08c8c52b32166285e92b5cae24439a0544087b4a23f15fe85200e08c3ebf115d`. Derived feature SHA-256 `f1cdf33a063b012a331ef09d4d007db327be17d4693ddc4e96854b9db14199d6`.

### Local verification and next capture

[prospective_receipt.py](../../prospective_receipt.py) writes only the dedicated ignored `private-data/paired-prospective-dec06-dec23.sqlite`. Keep the ledger and its normalized source evidence local. Readback validates stored digests and returns aggregate results plus the single example. [prospective_finals.py](../../prospective_finals.py) accepts approved normalized local JSONL shaped like the collector's receipts with registered organization and HTTPS host for each source. Final scoring requires two independent organizations, exact event identity and agreeing scores observed strictly after captured tip. Any reported actual tip at or before lock blocks settlement. Conflicting versions remain pending, including after a correction reverts. The original score receipt, if any, stays readable and each lock can have one score receipt.

Producer and verification commands run in separate Python processes. A repeat lock with the original capture reads the already recorded batch and returns the same summary without adding rows. Use `readback` for verification alone.

```sh
python3 -B prospective_receipt.py dry-run
python3 -B prospective_receipt.py declare
python3 -B prospective_receipt.py lock
python3 -B prospective_receipt.py readback
python3 -B prospective_receipt.py lock
python3 -B prospective_receipt.py settle
```

Producer, read-only summary and same-capture retry matched byte for byte at the checkpoint. The retry left the SQLite bytes unchanged. The settlement command reported no approved local official artifact and wrote no adjudication. Local clock timestamps and SHA-256 digests support local reproduction. They depend on the system clock and local ledger integrity.

Register the next explicitly approved CSV capture with its real UTC observation and exact SHA-256 in the local approval tuple. Select its index with `--approved-capture` for a dry-run and pre-tip lock as declared games enter the 72-hour horizon. A refresh preserves the denominator and earlier receipts. Register an explicitly approved local final artifact and per-game issuer registry only after verifying independent authority and actual retrieval time. No further approved live capture or official finals were available at this checkpoint.

### Project skill receipts

| Skill opened locally | Decision and artifact | Observed result |
| --- | --- | --- |
| [.omp/skills/plan-test-build/SKILL.md](../../.omp/skills/plan-test-build/SKILL.md) | Acceptance required a fresh pre-tip paired lock, exact readback and retry, and a separate settlement path. [Focused tests](../../tests/test_prospective_receipt.py) covered time bounds, expiry rollback, immutable writes, refresh and final disputes. | Intentional red for the missing ledger and then for the missing official adapter. All 10 focused tests passed. |
| [.omp/skills/source-evidence-gate/SKILL.md](../../.omp/skills/source-evidence-gate/SKILL.md) | Pinned the approved CBBD snapshot and its observed UTC timestamp. Froze the exact reported +9.374464 hosted edge and zero neutral from the earlier cohort’s season-2025 preseason mean of 2,099 hosted Division I proxy games. Equal team features yield +9.374464 hosted. | Capture digest verified. Real locks pending with zero scored. Official final matching exercised on labeled synthetic cases. |
| [.omp/skills/independent-review/SKILL.md](../../.omp/skills/independent-review/SKILL.md) | Read-only check in a separate process, same-capture byte comparison, schema checks, base replay comparison and `git diff --check`. This implementation handoff supplies the independent reviewer’s inputs. | All 78 Python tests, 9 Node tests and 3 snapshot checks passed. The existing `--replay` output matched the exact base byte for byte. Separate reviewer verdict pending. |

### Independent prospective readback

Producer task `c0265651-704e-4e0e-89d9-e52b5d892f4d` handed commit `5c4eb30` and the isolated ledger to Gemini 4 Neon review task `f1cef50b-1f23-473e-91bb-ee05a26491a6`. The reviewer opened the same three project skills, passed the read-only check, and independently recomputed both Vermont–Florida forecasts over exactly 1,418 frozen prior finals. Separate readbacks agreed. The producer's same-capture retry and the review left the database bytes unchanged at SHA-256 `5d15ea4c208fef772be2e438d19e357f4f1d83b26b74c780be83bf1dd6951cd7`.

The coordinator addressed both review notes. Declared-only readback keeps the full denominator, and adjudication requires a prior lock batch. Future readback validates each score against its frozen lock and original official evidence prefix. Paired MAE uses only currently accepted scored pairs. The targeted red run showed one failure and two errors. The green run passed 12 focused tests, 80 Python tests, 9 Node tests, four snapshot checks, and `git diff --check`. The live readback stayed byte-identical to `5c4eb30`, with 89 pending and zero scored. Final verification of this checkpoint uses `python3 -B prospective_receipt.py readback`.

## Prospective receipt performance

`prospective_receipt.py dry-run` and `lock` now use one snapshot-local replay
of ordered UTC-day history. The engine retains counts, ratings and five
margins per team during the replay. It still emits the full auditable history.
The original source-hashed recipe stays callable through `evaluate`.
`implementation_sha256` tracks the active source separately. Settlement
validates receipts at their original official batch and keeps equal-row
deduplication, registration checks and competing same-issuer versions.

### Measured on Mac, Python 3.11.0

Both versions used the same approved December 3 capture, archive declaration
at 07:57:46Z and freeze at 07:57:50Z on December 6, 2026. Each assessed 527
games, with 89 candidate locks and 1,418 prior finals. The benchmark invokes
only load, declare and prepare in memory. Prepare receives empty implementation
provenance on both versions. Canonical output SHA-256 is
`b20126ea1f55974cf294ca9236a51696ace960a868049a6886e7c041e6575ca3`.
The model digest remains
`c9e80d54112659ac70d2e1bf2cdb1535fa9aa8a319c11133fbbcf118d849bd91`.

| Measured metric | Baseline `30cbf02` | Candidate |
| --- | ---: | ---: |
| Warm prepare median, 11 runs | 231.012 ms | 45.994 ms |
| Warm prepare min–max | 222.603–252.781 ms | 43.497–96.433 ms |
| Prepare traced allocation peak, separate run | 3,179,217 B | 3,149,581 B |
| Load + declare + prepare median, 11 fresh processes | 433.541 ms | 266.019 ms |
| Load + declare + prepare min–max | 427.212–501.925 ms | 247.039–301.378 ms |
| Fresh process peak RSS, median | 36,691,968 B | 35,176,448 B |
| Fresh process peak RSS, min–max | 34,230,272–37,908,480 B | 32,100,352–37,441,536 B |
| Project Python lines, excluding tests and benchmark | 3,028 | 3,098 |
| Test Python lines | 1,297 | 1,381 |
| Benchmark Python lines | 0 | 59 |

Warm preparation was 5.02× faster and fresh-process computation was 1.62×
faster by median, rounded down. Fresh-process timing starts after imports
and ends before aggregate hashing. The former 91 feature calls visited
129,038 history rows, while snapshot feature replay visits 1,418. Capture
parsing, eligibility, serialization and audit history still cost time and
memory. The live SQLite file stayed 1,040,384 bytes with SHA-256
`5d15ea4c208fef772be2e438d19e357f4f1d83b26b74c780be83bf1dd6951cd7`.
Readback output matched byte for byte, with 89 pending and zero scored.
The original synthetic `next_event_receipt.py --replay` also matched byte
for byte. Settlement performance evidence is synthetic only.

### Reproduction and review

```sh
baseline=/path/to/read-only-30cbf02-worktree
PYTHONPATH="$baseline" python3.11 -B benchmarks/prospective_prepare.py warm
PYTHONPATH=. python3.11 -B benchmarks/prospective_prepare.py warm
for modules in "$baseline" .; do
  for run in {1..11}; do
    PYTHONPATH="$modules" python3.11 -B benchmarks/prospective_prepare.py process
  done
done
python3.11 -B -m unittest discover -s tests -v
node --test showcase/*.mjs
for builder in build build_field build_archive build_scouting_story; do
  python3.11 -B "showcase/$builder.py" --check
done
git diff --check
```

The focused red cases measured four legacy feature calls and 12 registry
validations on repeated scoring batches. Both passed after implementation,
with zero legacy calls during preparation and two registry validations on
readback. Full verification passed 82 Python tests, 9 Node tests and four
builders. The next step is an independent rerun of canonical parity and the
timing distribution. Watch for drift between the pinned and active evaluator
paths when changing recipe rules. Live collector and settlement throughput
need separate evidence.

### Follow-up to independent review

Review `5e133b4b-9e9f-48fb-a13a-e58c0fae4db8` reproduced archived parity and
found two issues in `c60577c`. A changed fast evaluator could emit forecasts
under the frozen configuration, and an idle batch still replayed all feature
history. The regression tests first demonstrated both. The active plan now
checks a pinned source fingerprint of the class, executing callable code and
project dependencies, plus recipe constants. New lock documents store
`execution_plan_sha256` separately from the recipe and implementation hashes.
If the plan changes or its source is unavailable, preparation fails before
writing any receipts. The reference evaluator remains callable. The check
assumes the shipped Python runtime and standard library.

A wrapped evaluator that added five to the rolling prediction, replaced
snapshot methods, a changed recipe constant and unavailable source all failed
closed in synthetic lock tests. A fresh process also rejected an on-disk
five-point edit with the frozen model digest intact. The plan now materializes
team state only after the first successful schedule precheck. The parity
fixture verifies both finals from a same-day doubleheader stay in order.

#### Same-machine follow-up measurements

Eleven runs per entry on Mac Python 3.11.0 using the same approved archive as
above. The idle workload marks all 527 members already locked in memory. Each
version still emits the same full audit history. Feature visits were counted
in a separate profiled run. Fresh-process medians include first-use source
inspection.

| Metric | Prior optimization `c60577c` | Audited lazy plan |
| --- | ---: | ---: |
| Warm prepare median (min–max), ms | 50.851 (48.233–55.305) | 45.320 (43.388–49.415) |
| Idle prepare median (min–max), ms | 30.832 (29.744–32.938) | 28.624 (26.929–31.796) |
| Idle feature replays / history visits | 1 / 1,418 | 0 / 0 |
| Warm prepare traced peak, B | 3,152,285 | 3,146,413 |
| Idle prepare traced peak, B | 3,145,577 | 3,145,593 |
| Fresh-process median (min–max), ms | 263.084 (251.094–300.086) | 278.854 (269.375–288.270) |
| Fresh-process RSS median (min–max), B | 36,294,656 (33,603,584–37,093,376) | 37,666,816 (37,023,744–40,824,832) |
| Project Python lines excluding tests and benchmark | 3,098 | 3,148 |
| Test Python lines | 1,381 | 1,466 |
| Benchmark Python lines | 59 | 79 |

The fresh-process median increased by 15.769 ms versus the first optimization
in this run. Archived prepare and model digests above match exactly. The
active plan hash is
`f44a117923253bd0a2284d3757a549efc377692a411343ac20b984ba9ebb3ebe`.
The live ledger size and SHA-256 above still match. Exact readback stdout
SHA-256 is `c654391b5af664a664b78ecee084311dd3f28bb046c8d2d6d5c9730468699296`.
Original synthetic replay stdout SHA-256 is
`b140d35933d2aceb3d7cec373284e6d9e7c6f7f325d21f06c0474c69d2aa0a18`.

For the before run, put `git show c60577c:prospective_receipt.py` in a
temporary module directory, expose the unchanged `next_event_receipt.py` in
that directory, and prepend it to `PYTHONPATH` in the commands below. The
benchmark needs only tracked code and its existing approved archive.

```sh
PYTHONPATH=. python3.11 -B benchmarks/prospective_prepare.py warm
PYTHONPATH=. python3.11 -B benchmarks/prospective_prepare.py idle
for run in {1..11}; do
  PYTHONPATH=. python3.11 -B benchmarks/prospective_prepare.py process
done
```

The verification commands in the preceding section passed with 86 Python
tests, 9 Node tests and four builders. An independent rerun should recheck
frozen parity, plan rejection and cold-start cost.

#### Bind the audited plan to its recipe

Review task `676c3a03-a45e-42e5-a9af-9ad31a0dc580` reproduced the speedup and
found that a new declaration could still bind a changed reference recipe to
the old fast plan. It also found that the idle benchmark assumed the baseline
had the new snapshot class. Declaration and preparation now reject a recipe
outside the audited plan–config pair, and the benchmark counts the legacy
feature call when running the baseline. The new regression failed before
the fix and passed afterward.

Rechecked on Mac Python 3.11.0 against `30cbf02` using the unchanged approved
archive. Warm and idle modes each used 11 timed runs. Fresh-process mode used
11 alternating pairs.

| Metric | Baseline | Audited plan with recipe binding |
| --- | ---: | ---: |
| Warm prepare min / median / max, ms | 216.181 / 224.238 / 249.650 | 46.785 / 48.792 / 56.100 |
| Idle prepare median, ms | 28.604 | 28.230 |
| Warm traced peak, bytes | 3,181,713 | 3,148,301 |
| Fresh-process min / median / max, ms | 427.853 / 440.899 / 495.355 | 268.972 / 279.412 / 320.635 |
| Fresh-process peak RSS median, bytes | 36,777,984 | 39,124,992 |
| Live SQLite bytes | 1,040,384 | 1,040,384 |
| Production Python lines | 3,028 | 3,157 |
| Test Python lines | 1,297 | 1,479 |
| Benchmark Python lines | 0 | 80 |

The same 527 assessments, 89 lock candidates and 1,418 prior finals produced
the exact archived digest above. The idle runs had identical output and
zero feature-history visits. Original replay and live readback stayed
byte-identical. The ledger was read only and its SHA-256 stayed unchanged.
The bound execution-plan SHA-256 is
`ff5bee799b2d6ce9aaa8330102cd25036301505942a0e60fc8bdc916f7c5771d`.
Full verification passed 87 Python tests, 9 Node tests and four builders.

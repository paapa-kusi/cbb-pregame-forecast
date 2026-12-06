# Engineering upgrade brief

Base `6ed62d5`, tracked-files snapshot via `git archive` (94 files). No code changed, no tests run, no network calls except public documentation pages. Date 2026-12-06.

## 1. Measured complexity (`uvx radon cc -s -a .`, radon wall time 2.5 s, measured)

- 434 blocks, average **A (4.79)**. 114 blocks are CC >= 6; **47 rows are CC >= 11** (table below; a few test methods appear twice as class and method rows).
- Maintainability index: `market_eval.py` C (0.00), `cohort.py` C (0.00), `prospective_receipt.py` C (0.00), `next_event_receipt.py` C (8.20), `tests/test_market_eval.py` C (0.81). Everything else A.
- LOC (radon raw): 6,900 total. Root modules 3,951 (13 files), tests 2,662 (13 files), showcase and benchmarks 287 (5 files). These are Python-only radon physical lines. The integration audit separately counted 5,057 product lines including JavaScript, CSS and HTML, 2,940 test lines, and 913 Markdown lines. Archive material is tracked separately from product code.
- Duplication (`symilar -d 6`): 23 duplicate lines of 6,900 (**0.33%**), so literal copy-paste is low. The duplication is structural: see #6 below. `declare`, `settle` and `normalize` each exist in two or three modules; `_utc_now`/`_now` are defined separately in `forecasts.py` and `cohort.py`; hashing/canonical JSON appears in 10 files.

### CC >= 11 inventory (CC, file, function, lines, length)

| CC | File | Function | Lines | Len |
|---|---|---|---|---|
| 90 | market_eval.py | evaluate | 531-724 | 194 |
| 58 | next_event_receipt.py | adjudicate | 185-243 | 59 |
| 48 | market_eval.py | normalize | 124-232 | 109 |
| 44 | cohort.py | declare | 92-154 | 63 |
| 38 | results_pass_audit.py | pilot | 54-125 | 72 |
| 37 | field.py | load_capture | 18-60 | 43 |
| 36 | app.py | main | 22-142 | 121 |
| 30 | cohort.py | _prediction | 215-257 | 43 |
| 28 | historical.py | load_exports | 34-85 | 52 |
| 27 | cohort.py | report | 347-389 | 43 |
| 23 | cohort.py | _metrics | 317-344 | 28 |
| 22 | results_pass_audit.py | safe_link | 25-51 | 27 |
| 22 | prospective_finals.py | normalize | 76-112 | 37 |
| 22 | prospective_finals.py | decision | 140-167 | 28 |
| 22 | market_eval.py | eff_predict | 320-359 | 40 |
| 21 | market_eval.py | fit | 372-409 | 38 |
| 21 | cohort.py | capture | 157-195 | 39 |
| 20 | prospective_receipt.py | record | 692-740 | 49 |
| 20 | prospective_receipt.py | declare | 157-193 | 37 |
| 20 | next_event_receipt.py | lock_document | 137-181 | 45 |
| 20 | forecasts.py | settle | 100-137 | 38 |
| 19 | results_pass_audit.py | retrospective | 163-221 | 59 |
| 19 | prospective_receipt.py | settle | 640-683 | 44 |
| 19 | prospective_receipt.py | normalized_cbbd | 91-121 | 31 |
| 18 | prospective_receipt.py | public_summary | 496-540 | 45 |
| 18 | observations.py | observe | 95-121 | 27 |
| 16 | prospective_receipt.py | ledger_state | 543-567 | 25 |
| 16 | frozen_retrospective_audit.py | audit | 114-186 | 73 |
| 16 | cohort.py | _outcome | 280-295 | 16 |
| 15 | tests/test_market_eval.py | make_doc | 26-77 | 52 |
| 15 | prospective_receipt.py | fast_plan_sha256 | 384-403 | 20 |
| 15 | prospective_receipt.py | evaluate | 215-242 | 28 |
| 15 | forecasts.py | issue | 71-97 | 27 |
| 14 | tests/test_market_eval.py | ExactCutoffPastInvarianceTest (class) | 738-763 | 26 |
| 14 | prospective_receipt.py | evaluate_snapshot | 280-304 | 25 |
| 13 | tests/test_market_eval.py | test_exact_cutoff_corrections_never_change_that_or_earlier_forecasts (+ method row) | 739-763 | 25 |
| 13 | prospective_finals.py | registered_sources | 52-73 | 22 |
| 13 | observations.py | replay | 124-151 | 28 |
| 13 | frozen_retrospective_audit.py | resample | 75-99 | 25 |
| 12 | tests/test_market_eval.py | test_validation_site_edge_is_asof_not_full_train_mean (+ method row) | 547-562 | 16 |
| 12 | next_event_receipt.py | validate_version | 47-66 | 20 |
| 12 | market_eval.py | calibration | 516-526 | 11 |
| 11 | prospective_receipt.py | connect | 328-347 | 20 |
| 11 | next_event_receipt.py | features | 106-134 | 29 |
| 11 | frozen_retrospective_audit.py | paired_errors | 30-56 | 30 |
| 11 | field.py | backtest | 104-133 | 30 |

Concentration: `market_eval.py` `evaluate` (90) is the single worst block; 8 blocks are CC >= 30; `cohort.py` and `prospective_receipt.py` hold 7 and 10 of the >= 11 rows. Raw `radon cc -j`, `mi`, `raw` outputs are in the scratchpad (not committed).

## 2. Timings (archived or synthetic only; none re-measured here)

- Archived (FINDINGS.md, measured by earlier work): feature-history visits 129,038 -> 1,418 on one workload; warm median prepare 255.239 ms -> 55.744 ms; peak RSS 36,777,984 -> 39,124,992 bytes.
- Synthetic (docs/defensive-review.md): fit 0.034 / 0.098 / 0.352 s for 16 / 32 / 64 train games (roughly quadratic). Not full-season throughput.
- On 21 alternating fresh invocations, direct forecast help p50/p95 was 161.219/185.265 ms and the CLI facade was 333.536/414.597 ms. Output was byte-identical. This measures startup, not backtest runtime. Re-run on public main before optimizing.

## 3. Free documented actual closing-quote sources (publisher docs only; docs read 2026-12-06; no data fetched)

| Source | Closing quote? | Timing | Cost | Rights |
|---|---|---|---|---|
| The Odds API | `basketball_ncaab` spreads listed; docs do not define a "closing" value. Closing = last snapshot at/before `commence_time` under a declared rule (our inference). | Historical snapshots since 2020-11-16 for NCAAB; 10-minute cadence, 5-minute from Sept 2022; `date` returns closest snapshot <= requested time | Historical is **paid-only** (10 credits/region/market). Not free. | Terms (updated 2026-08-31) allow storing, derived values, model training; prohibit standalone redistribution of raw data. [History](https://the-odds-api.com/historical-odds-data/) · [Terms](https://the-odds-api.com/terms-and-conditions.html) |
| CollegeBasketballData | "Betting lines 2013-present"; docs say provider, opening line, total and moneyline coverage varies. Spread/closing not named. | No quote timestamp documented | Free key exists (`/key`); tier quotas and price not read | May cache privately and publish independent analyses/models; may not publish API data as a dataset. [Lines schema](https://api.collegebasketballdata.com/api/lines) · [Terms](https://collegebasketballdata.com/terms) |
| hoopR / sportsdataverse | No odds timestamps in public catalog (per existing docs/market-data.md) | n/a | Free | Code MIT; upstream data rights not granted by that. [Data catalog](https://github.com/sportsdataverse/hoopR-mbb-data) |
| HoopsAPI | Documents per-game archived main lines and moneylines on its free plan | Last collected prices before listed start; every 10 minutes. Full-season NCAAB inventory and exact archived per-book timing still need verification. | Free at 10 requests/day, key required. Published bulk downloads cover NBA. | Terms permit use for your own purposes and forbid raw redistribution. Public derived-results use needs confirmation. [NCAAB documentation](https://hoopsapi.com/leagues/ncaab) · [Archive schema](https://hoopsapi.com/docs) · [Terms §§3, 5, 8](https://hoopsapi.com/legal/terms) |
| Owls Insight | Documents closing odds by event and provider, with provenance classes | Provenance classes mix published closes and derived snapshots. Check separately. | Historical API is paid. Free samples do not establish seasonal coverage. | No acquisition in this pass. [Archive documentation](https://owlsinsight.com/historical-odds-api) |

No free source has verified multi-season coverage, quote availability, and permission for the intended public result. HoopsAPI is a candidate for a rights and coverage check. No accounts, paid access, or data downloads were used.

### External comparators

Ken Pomeroy describes adjusted offense and defense per 100 possessions, neutral-site comparison, adjustments for opponent quality and timing, and separate tempo. The evaluator has a possession-based fixture model. It has no validated real-season performance, no comparable published timestamped rating series, and no matched closing-line result. Compare these methods on the same games before judging the performance gap. [Rating glossary](https://kenpom.com/blog/ratings-glossary/) · [Methodology update](https://kenpom.com/blog/ratings-methodology-update/)

Use rolling forecasting origins with training data available strictly before each prediction. Preserve a separate calibration window and an untouched evaluation season. Report quote coverage, matched exclusions, and team/day dependence. [Time-series cross-validation](https://otexts.com/fpp3/tscv.html)

## 4. Top 10 ranked improvements

Ranking = risk reduction per effort, evidence-protecting first. Effort S <= 0.5 day, M ~1 day, L 2+ days.

| # | Improvement | Proof (evidence) | Move | Metric | Effort |
|---|---|---|---|---|---|
| 1 | Record baseline before touching anything: test wall time, golden outputs, radon JSON | No archived suite timing; README quickstart + `check_snapshots.sh` exist | Script that runs the 3 quickstart commands and stores hashes/timings in a local evidence file | Baseline committed; all later diffs compare against it | S |
| 2 | Split `market_eval.evaluate` (CC 90, 194 lines) | Worst block; `market_eval.py` MI 0.00 | Extract per-stage functions (split, fit, predict, score, intervals, calibration) with guard clauses; keep signature | CC ≤ 10 per function; frozen/synthetic outputs byte-identical | L |
| 3 | Split `market_eval.normalize` (48) | Schema validation mixed with transformation | Table-driven field validators, named predicates | CC <= 10; same quarantine results on fixtures | M |
| 4 | Split `next_event_receipt.adjudicate` (58) | Receipt integrity logic; core claim | Pull decision rules into named predicates / lookup table | CC ≤ 10; replay decisions md unchanged (NEXT_EVENT_DECISIONS.md) | M |
| 5 | Refactor `cohort.declare`/`_prediction`/`report`/`_metrics` (44/30/27/23) | `cohort.py` MI 0.00, 4 blocks >= 23 | Extract validation, schema-based spec checks | CC ≤ 10 each; tests/test_cohort.py green | M |
| 6 | One shared `ledger_core` (time, canonical JSON, sha) | `_utc_now` defined in 2 files, hashing in 10; three `settle` and three `declare` | Shared helpers only; do not merge domain logic | Duplicated helper definitions -> 1; no behavior change | M |
| 7 | Decompose CLI `app.main` (36) and loaders `field.load_capture` (37), `historical.load_exports` (28) | CC 28-37 in I/O boundary code | Subcommand dispatch table, parser functions | CC <= 10; CLI output hash unchanged | M |
| 8 | Fix quadratic evaluation (prefix replay, repeated box-score walks) | Synthetic fit 0.034 -> 0.352 s as games 16 -> 64; archived replay win 255 -> 55.7 ms | Replay once, cache feature history per game | Same canonical output; measured speedup on same synthetic sizes (declare as measured vs estimated) | L |
| 9 | Pick a market quote source and gate on timing/rights | Section 3: no verified season-scale free source | Check free archive timing, coverage and terms first. Keep the real evaluation empty unless a source qualifies | Eligible matched games > 0 only with verified timestamps; coverage % reported | M (+ cost, user approval) |
| 10 | Slim `tests/test_market_eval.py` (52 tests, MI 0.81, `make_doc` CC 15) | Test module MI C | Fixture builders, parametrize repeated cases | MI > 20; test count preserved | S-M |

Order of work: 1 -> (2,3,5 in parallel with fresh worktrees) -> 4 -> 6 -> 7 -> 10 -> 8; 9 waits on source verification or explicit authorization for paid access. Each refactor reruns the 3 quickstart commands and compares to the #1 baseline; no refactor before this brief is reviewed.

## 5. Scope notes

- Skills read: `_skills/cyclomatic-complexity/SKILL.md` (thresholds 11-15 refactor now, 15+ must split). The prior portfolio roast and the basketball upgrade prompts were checked against the repository. Their headline market gap is an unmeasured hypothesis. Keep frozen historical forecast settings intact.
- Radon counts decision points only; behavior-preserving complexity moves are not proof of better accuracy.

## Published baseline for the first refactor

CPython 3.11.0 on an Intel Core i9-9880H Mac. Synthetic seed 2024, fixed bootstrap seed 7, 40 samples per size and mode. The warm timer starts after input decode; the fresh timer includes interpreter startup, decode, evaluation and JSON output. Modes ran in separate blocks.

| Training / matched evaluation games | Fresh p50 / p95 (ms) | Warm p50 / p95 (ms) | Compact report SHA-256 |
| ---: | ---: | ---: | --- |
| 50 / 36 | 526.3 / 626.8 | 461.1 / 511.3 | `c007bfce9eea02569fc2bd18162bb9894823e8904122b4984bd6ab44f3b0f32e` |
| 100 / 60 | 1,238.8 / 1,652.5 | 1,272.0 / 1,965.7 | `2329bcf0964e7cf59e14f112660175428dd86d60332deb3ebefbd91e4a5895aa` |

At 50/36, bootstrap work accounted for about 53% of the separately timed run. At 100/60, efficiency prediction accounted for about 63%. Timing variation and different fixture schedules limit comparisons across sizes. There is no season-scale timing yet.

Published code baseline `31aa19c`: 5,199 physical product lines (including builders and runnable audit), 3,096 test lines, 385 current documentation lines, and 425 archived documentation lines. The two fixture report hashes and the frozen receipt replay must remain unchanged during refactoring.

## Efficiency indexing result

The evaluator now indexes already-eligible efficiency rows by team, so the rating
passes visit each team's games in the same order without scanning unrelated games.
Team order, matchup orientation, ridge penalties, and all observation cutoffs
stay fixed. Two additional physical product lines support the index.

| Synthetic 64-team slate, 240 train and 100 test games | Baseline median | Indexed median |
| --- | ---: | ---: |
| Implementation run | 19.858 s | 2.759 s |
| Independent review | 20.038 s | 3.226 s |

Each run used three alternating timing pairs on CPython 3.12.1 and an Intel Core
i9-9880H. The independent range was 19.223–20.184 s before and 3.186–3.307 s after.
All three synthetic reports, including the two published goldens, matched
byte-for-byte. Unrounded ratings matched at four cutoffs and three penalties on
CPython 3.12 and 3.13. The wider report SHA-256 was
`28c38dfe7563289fbfb33f47b74349b67e0505554dff35d4616334efa4b212a8`.

Reproduce the wider fixture from the repository root on the baseline `8de75e6`
and the indexed revision. The following command measures one evaluation in each
invocation, with report serialization outside the timer.

```sh
PYTHONPATH=tests python3.12 -B - <<'PY'
from hashlib import sha256
import json
from random import Random
from time import perf_counter
from market_eval import evaluate
from test_market_eval import make_doc

doc = make_doc(2024, 240, 100)
rng = Random(811)
teams = [f"W{i:02}" for i in range(64)]
for game in doc["games"]:
    game["home"], game["away"] = rng.sample(teams, 2)
start = perf_counter()
report = evaluate(doc)
print(perf_counter() - start)
print(sha256(json.dumps(report, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
PY
```

The timing evidence covers one generated slate and one machine. Peak memory,
full-season runtime, and real-market accuracy were outside this measurement.

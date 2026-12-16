# Pregame Ledger

College basketball forecasts committed to a public ledger before tip-off, then graded against the final score and the Vegas line. Men's and women's Division I.

[![CI](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/workflows/ci.yml) [![Pages](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/workflows/pages.yml/badge.svg?branch=main)](https://paapa-kusi.github.io/cbb-pregame-forecast/) [![MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE) [![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](#quickstart)

Open the [live site](https://paapa-kusi.github.io/cbb-pregame-forecast/): season record, today's slate with model vs Vegas spreads, and recent settled results. The earlier evidence experiments are kept in the repo under `showcase/workbench.html`.

## How it works

```
every 30 min   lock    ESPN schedule -> model -> forecasts for games tipping in the next 18 h
                       + the DraftKings line ESPN lists -> commit to the public ledger BEFORE tip
every morning  settle  past 72 h of finals -> grade model and Vegas on the same games
                       -> season MAE / Brier / win accuracy / ATS / closing-line value -> site
```

- **Model.** [`efficiency_model.py`](efficiency_model.py): opponent-adjusted ridge ratings from scores only, home court, margin cap, tempo scaling, recency weighting and last seasons' ratings as the prior. The live lock job and the backtest call the same `fit_predict` with the frozen [`model_params.json`](model_params.json). [Results and protocol](docs/model-v5.md).
- **Ledger.** [`live.py`](live.py) appends to `docs/evidence/live/ledger.jsonl` on the `live-ledger-data` branch. A forecast counts only if the commit that carries it is timestamped before tip, compared in whole seconds. Games that are postponed or never resolve get a `void` row; nothing stays pending.
- **Vegas.** Men's spreads come from ESPN's scoreboard (DraftKings). ESPN's women's scoreboard carries none, so The Odds API is polled for women's games, at most once every two hours, and covers only some of them. Since December 16, a forecast locked without a line records why.
- **Workflow.** [`live.yml`](.github/workflows/live.yml) runs both jobs, fails loudly on any intake error, empty active-day slate or unresolved lock, and redeploys the site when the ledger changes.

## Quickstart

From the repository root, run these three commands with Python 3.10+ and Node.js 22+.

```sh
python3 -B app.py compare
python3 -B -m unittest discover -s tests
node --test showcase/*.mjs && bash .github/ci/check_snapshots.sh
```

The first command prints this exact output for the bundled synthetic fixture.

```json
{
  "cutoff": "2025-03-20T19:15:00Z",
  "date_only_latest": {
    "correct": 2,
    "total": 4
  },
  "fixture": "synthetic",
  "metric": "exact source-ID match per labeled team-game, including abstention",
  "point_in_time": {
    "correct": 4,
    "total": 4
  }
}
```

The four labels check source selection, including when the brief should abstain. The other commands run the Python and JavaScript suites and verify that the committed showcase snapshots match their builders.

## Module map

| Path | Role |
| --- | --- |
| [`live.py`](live.py), [`espn.py`](espn.py), [`odds_api.py`](odds_api.py) | The live engine: ESPN intake, lock and settle jobs, verification and the season record |
| [`efficiency_model.py`](efficiency_model.py), [`efficiency_walkforward.py`](efficiency_walkforward.py), [`feed_walkforward.py`](feed_walkforward.py) | The shipped model, its Kaggle walk-forward and the same check on the live feed |
| [`app.py`](app.py), [`briefing.py`](briefing.py) | CLI entry point, cutoff-aware briefs, and the synthetic source-selection comparison |
| [`field.py`](field.py), [`observations.py`](observations.py) | Public schedule replay and the append-only observation ledger |
| [`forecasts.py`](forecasts.py), [`cohort.py`](cohort.py), [`prospective_receipt.py`](prospective_receipt.py) | Manual forecast pairs, cohort declarations, and prospective forecast receipts |
| [`next_event_receipt.py`](next_event_receipt.py) | Synthetic lock, withheld decision, and settlement replay |
| [`historical.py`](historical.py), [`frozen_retrospective_audit.py`](frozen_retrospective_audit.py), [`market_eval.py`](market_eval.py) | Historical baselines, the capped retrospective audit, and chronological market evaluation |
| [`ncaa_backtest.py`](ncaa_backtest.py) | Shared men’s and women’s season evaluation from the local competition archive |
| [`showcase/`](showcase/), [`tests/`](tests/) | Offline pages, snapshot builders, and regression tests |

## Results

Margin errors are in points. MAE is mean absolute error. Each paired comparison uses the same games for both forecasts.

| Evidence | Sample | Measured result or availability |
| --- | --- | --- |
| Men’s NCAA seasons ending 2022–2025, **shipped model** | 22,463 matched games | **MAE 8.963**, RMSE 11.376, Brier 0.1803 (previous Elo 9.346). Strict day-ordered walk-forward; parameters frozen on seasons ≤ 2021 except one (`prior_decay_tau`), chosen on the ESPN feed's 2025 and 2026 seasons. [Protocol, ablations, calibration](docs/model-v5.md) |
| Women’s NCAA seasons ending 2022–2025, **shipped model** | 21,560 matched games | **MAE 9.601**, RMSE 12.209, Brier 0.1548 (previous Elo 9.995). The 9.60 target was missed by 0.001. [Protocol](docs/model-v5.md) |
| Same model on the live feed’s own ESPN history, seasons 2025–2026 | 11,478 men’s / 11,174 women’s | MAE 9.182 men’s, 9.732 women’s, against 10.360 and 10.503 for the old Elo on the same games. One setting (`prior_decay_tau`) was chosen on this feed, so the live ledger is the clean holdout. |
| Men’s preregistered ordinal panel | 20,699 common games | Elo MAE 9.267, POM rank conversion 9.351, equal-weight panel 9.365. [All comparators and paired intervals](docs/ordinal-panel.md) |
| Synthetic source-selection fixture | 4 labeled team-games | Point-in-time matched 4/4 expected labels. Date-only matched 2/4. [Fixture](fixtures/mcneese-clemson.json) |
| Synthetic forecast receipt replay | 1 scored fixture pair and 1 withheld case | Absolute error was 2.0 for the incumbent and 0.29376 for rolling. Sparse history withheld the second decision. [Replay decisions](NEXT_EVENT_DECISIONS.md) |
| Capped retrospective | 795 matched holdouts across 24 UTC scoring days | Rolling MAE was 11.089769 and incumbent MAE was 11.409598. [Audit aggregate](frozen_retrospective_audit.json) |
| Manual pilot | 3 settled games | Candidate MAE was 10.8752 and baseline MAE was 8.8752. The candidate had higher error on two games, including Baylor–Memphis, where its adjustment added 3 points of error. [Outcome card](showcase/basketball-outcome.html) |
| Retired first pilot (4-day cold-start Elo) | 89 frozen locks, 1 settled pair; 88 quarantined, [see why](docs/evidence/legacy-quarantine.md) | Florida 87–47 Vermont. Absolute margin error was 25.93 points for the incumbent and 23.66 for rolling. [Scoreboard and sources](showcase/scouting-story.html#checkpoint) |
| Live ledger vs Vegas | accumulating from the first locked game | Locked pre-tip with the DraftKings line ESPN lists. Model MAE, Vegas MAE, against-the-spread record and closing-line value on the same games are on the [live site](https://paapa-kusi.github.io/cbb-pregame-forecast/). Few women’s games have a line. |

## Development

Run the Quickstart checks before changing the engine or showcase. The fixture regression gate also runs on its own.

```sh
python3 -B .github/ci/check_fixture.py
```

The [design notes](DESIGN.md) describe cutoff ordering, receipt integrity, and correction handling. See the [data guide](data/README.md) for capture formats and commands that require approved local inputs.

The [CI workflow](.github/workflows/ci.yml) defines the validation checks, and the [Pages workflow](.github/workflows/pages.yml) packages the static showcase after validation.

## Limitations

- The 2022–2025 evaluation uses game days as an availability proxy. The separate 795-game archive is capped.
- The frozen men’s ordinal comparisons did not produce a rank. The full intersection was empty, and three of the 14 high-coverage systems lacked a training fit. The competition supplies no women’s ordinal benchmark. [Coverage](docs/season-results.md)
- The live ledger started empty for the shipped model, so its record is still small; the site shows the current count. The retired nightly job's rows (4-day Elo) are excluded from the headline; [see why](docs/evidence/legacy-quarantine.md). The manual pilot has three settled games, and the synthetic checks exercise code behavior on generated inputs.
- The women's Kaggle MAE (9.6012) missed the 9.60 target by 0.0012. `prior_decay_tau` was chosen on the ESPN feed's 2025 and 2026 seasons (2024–25 and 2025–26), so those feed numbers are a selection-contaminated comparison. v5.1 was also built after v5's 2022–2025 results were known, so those seasons are not a blind test of it either. The live ledger is the clean holdout.
- A receipt digest verifies the recorded content. Timing still depends on the local clock and source evidence. Scheduled tip can be the only available tip time.

## Roadmap

- Let the live ledger accumulate, then report model vs Vegas on a season-sized sample. The headline bar is matching the closing line within half a point on the same games, with the interval inside that band. Today there are no settled pairs.
- Close the women's Vegas gap: ESPN rarely lists women's lines, and The Odds API lists only a few games a day.

## License

Project code is available under the [MIT License](LICENSE), copyright © 2026 Paapa Kusi. See the [data guide](data/README.md) and [market source audit](docs/market-data.md) for source provenance and upstream terms.

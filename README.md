# Pregame Ledger

Rebuild a college basketball scouting brief from pre-tip evidence and compare men’s and women’s margin forecasts on frozen season splits.

[![CI](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/workflows/ci.yml) [![Pages](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/workflows/pages.yml/badge.svg?branch=main)](https://paapa-kusi.github.io/cbb-pregame-forecast/) [![MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE) [![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](#quickstart)

![Pregame Ledger showcase screenshot showing the synthetic McNeese–Clemson matchup and replay links](docs/images/showcase.png)

Open the [hosted showcase](https://paapa-kusi.github.io/cbb-pregame-forecast/) or [the offline page](showcase/index.html) from disk. Move the cutoff in the synthetic McNeese–Clemson replay, trace the [archived Clemson–Syracuse schedule change](showcase/index.html#archive-case), or follow the [scouting story](showcase/scouting-story.html) from evidence to settlement. The [season tables](showcase/scouting-story.html#season-results) share one league selector.

## Why

Box scores can be corrected and tip times can move. A game date alone cannot tell you when a particular revision became available. Pregame Ledger uses an exclusive cutoff, records which evidence supported the decision, and tracks forecast issuance and settlement separately so every scored pair has a traceable history.

## Features

- Replay team form with the selected source revisions visible. Missing or ineligible evidence can leave a brief empty.
- Freeze incumbent and rolling forecasts on the same eligible games. Receipts preserve the inputs and model configurations used at lock.
- Adjudicate from eligible observed finals. Keep conflicts, late evidence, and insufficient history visible in the audit trail.
- Open the static showcase and run the bundled fixture checks offline.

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
| Men’s NCAA seasons ending 2022–2025 | 22,463 matched games | Elo MAE 9.346 points, site baseline 11.191. [Metrics, intervals and calibration](docs/season-results.md#mens-division-i) |
| Men’s preregistered ordinal panel | 20,699 common games | Elo MAE 9.267, POM rank conversion 9.351, equal-weight panel 9.365. [All comparators and paired intervals](docs/ordinal-panel.md) |
| Women’s NCAA seasons ending 2022–2025 | 21,560 matched games | Elo MAE 9.995 points, site baseline 14.197. [Metrics, intervals and calibration](docs/season-results.md#womens-division-i) |
| Synthetic source-selection fixture | 4 labeled team-games | Point-in-time matched 4/4 expected labels. Date-only matched 2/4. [Fixture](fixtures/mcneese-clemson.json) |
| Synthetic forecast receipt replay | 1 scored fixture pair and 1 withheld case | Absolute error was 2.0 for the incumbent and 0.29376 for rolling. Sparse history withheld the second decision. [Replay decisions](NEXT_EVENT_DECISIONS.md) |
| Capped retrospective | 795 matched holdouts across 24 UTC scoring days | Rolling MAE was 11.089769 and incumbent MAE was 11.409598. [Audit aggregate](frozen_retrospective_audit.json) |
| Manual pilot | 3 settled games | Candidate MAE was 10.8752 and baseline MAE was 8.8752. The candidate had higher error on two games, including Baylor–Memphis, where its adjustment added 3 points of error. [Outcome card](showcase/basketball-outcome.html) |
| Paired prospective checkpoint | 89 frozen locks, 1 settled pair | Florida 87–47 Vermont. Absolute margin error was 25.93 points for the incumbent and 23.66 for rolling. [Scoreboard and sources](showcase/scouting-story.html#checkpoint) |
| Real closing-line evaluation | 0 eligible matched games | Real market MAE, against-the-spread results, and market calibration are unavailable. The archive has no verified closing-spread match. [Market source audit](docs/market-data.md) |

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
- The manual pilot has three settled games. The paired prospective checkpoint has one settled pair, and the synthetic checks exercise code behavior on generated inputs.
- A receipt digest verifies the recorded content. Timing still depends on the local clock and source evidence. Scheduled tip can be the only available tip time.

## Roadmap

- Settle a predeclared prospective cohort from eligible official finals and report locked, withheld, and scored coverage alongside paired errors.
- Evaluate on untouched seasons after obtaining an approved, designated closing spread with a verified game match.

## License

Project code is available under the [MIT License](LICENSE), copyright © 2026 Paapa Kusi. See the [data guide](data/README.md) and [market source audit](docs/market-data.md) for source provenance and upstream terms.

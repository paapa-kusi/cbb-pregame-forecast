# Maintainer handoff

Baseline `a1a9639`, verified December 7, 2026. [Main CI](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/runs/47703196493) passed. [GitHub Pages](https://paapa-kusi.github.io/cbb-pregame-forecast/) serves the archived and fixture showcase from the [last deployment](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/runs/47697549195). It has no current-slate forecast or running scoreboard.

| Path | Current contract |
| --- | --- |
| [Showcase](showcase/) and [briefing](briefing.py) | Static offline pages, cutoff replay and dated source evidence. Run `python3 -B app.py compare` from a fresh clone to verify the bundled fixture. |
| [Forecast CLI](app.py) and [paired ledger](prospective_receipt.py) | Local pre-tip lock, readback, official settlement and correction handling. The future cohort approval and official artifact registry are empty. The last verified checkpoint was 89 locks and zero settled pairs. |
| [Retrospective CLI](ncaa_backtest.py) and [protocol](docs/engineering/season-backtest-plan.md) | Reads the official local Kaggle archive and emits aggregate 2022–2025 metrics on matched games. Official data has yet to run. |

## Open work

1. Run the frozen retrospective once the official Kaggle ZIP is available. The CLI is installed locally. The token file and the competition ZIP are absent. The account owner already has the setup steps.
2. Verify a permitted forecast-day schedule, pre-tip evidence, and an official final source. Connect the approved inputs to a public scoreboard with source timestamps, coverage, and uncertainty. Keep market fields unavailable when their source is missing. [Source audit](docs/market-data.md)
3. Reduce complexity and remove duplicate code with exact output parity. Preserve the locked evidence, the fixture label, and the archive and prospective separation. [Baseline and gates](docs/engineering/production-acceptance.md)

[Design](DESIGN.md) · [Competitive comparison](docs/competitive.md) · [Measured findings](FINDINGS.md) · [Archived engineering evidence](docs/archive/PERFORMANCE_AND_EVIDENCE.md)

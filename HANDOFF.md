# Maintainer handoff

Verified December 7, 2026. [Main CI](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/workflows/ci.yml) covers the tracked inputs. [GitHub Pages](https://paapa-kusi.github.io/cbb-pregame-forecast/) serves the archived and fixture showcase. See the [Pages deployment history](https://github.com/paapa-kusi/cbb-pregame-forecast/actions/workflows/pages.yml). The scoreboard is a dated snapshot. Updates require reviewed final evidence.

| Path | Current contract |
| --- | --- |
| [Showcase](showcase/) and [briefing](briefing.py) | Static offline pages, cutoff replay and dated source evidence. Run `python3 -B app.py compare` from a fresh clone to verify the bundled fixture. |
| [Forecast CLI](app.py) and [paired ledger](prospective_receipt.py) | Local pre-tip lock, readback, official settlement and correction handling. The future cohort approval and official artifact registry are empty. Verified readback on December 7 showed 89 locks, one scored pair, and 88 pending. |
| [Retrospective CLI](ncaa_backtest.py) and [protocol](docs/engineering/season-backtest-plan.md) | Reads the official local Kaggle archive. The shared CLI produced [2022–2025 results](docs/season-results.md) for 22,463 men’s and 21,560 women’s games. |

## Open work

1. Keep the approved competition ZIP local and gitignored. The men’s all-system and secondary ranks were withheld by the frozen protocol. Neither league has a verified closing-line match.
2. Verify a permitted forecast-day schedule, pre-tip evidence, and an official final source. Connect the approved inputs to a public scoreboard with source timestamps, coverage, and uncertainty. Keep market fields unavailable when their source is missing. [Source audit](docs/market-data.md)
3. Reduce complexity and remove duplicate code with exact output parity. Preserve the locked evidence, the fixture label, and the archive and prospective separation. [Baseline and gates](docs/engineering/production-acceptance.md)

[Design](DESIGN.md) · [Competitive comparison](docs/competitive.md) · [Measured findings](FINDINGS.md) · [Archived engineering evidence](docs/archive/PERFORMANCE_AND_EVIDENCE.md)

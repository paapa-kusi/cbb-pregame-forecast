# Retrospective season backtest

Use the [2026 Kaggle competition](https://www.kaggle.com/competitions/march-machine-learning-mania-2026/data).
Competition rules §4 permits use and restricts sharing the underlying data.
Store the official download and raw inputs under ignored `private-data/kaggle/`.
Report aggregate metrics only. [Kaggle rules](https://www.kaggle.com/competitions/march-machine-learning-mania-2026/rules)

## Freeze before results

- Hold out seasons ending in 2022, 2023, 2024, and 2025. Keep 2026 outside the primary result because the competition archive was assembled during that season. Check coverage before interpreting each season.
- Tune models and fit ordinal transformations on seasons ending by 2016. Calibrate probabilities on seasons ending in 2017–2021 using forecasts generated from those frozen settings. Apply the same model settings and calibrators to all four holdouts.
- Forecast the entire season-day slate before updating any team from that day's games. Use only rankings dated strictly before the game day and in the same season. Never fill a missing prior rank from a later snapshot. Game-day granularity is an archive proxy for publication availability.
- Compare zero margin, the fitted site effect, margin Elo with season carryover, and regularized opponent-adjusted offense, defense and tempo. Start with those baselines. Compare public ordinal systems as benchmarks rather than as model inputs.
- Estimate each side's game possessions as field-goal attempts minus offensive rebounds plus turnovers plus 0.475 times free-throw attempts. The resulting box totals include overtime when played. If either side lacks a usable box, that final updates score-based state and contributes no efficiency observation. The site-only baseline uses a fixed training mean. Elo and efficiency update a separate venue estimate after each full day. Efficiency subtracts this earlier estimate from the observed home margin before fitting team strengths. The model and scorecard orient venue, final margins, and ranking gaps to the lower team ID. [Possessions method](https://kenpom.com/blog/ratings-glossary/)
- Inventory every ranking-system code in the archive. Use only systems with rows in the declared holdout seasons as leaderboard participants, and report their coverage. To rank systems, use one common set of games across all reported participants and state which systems were excluded and why. Require the all-system intersection to retain at least 50% of otherwise eligible games in each held-out season and at least 100 games per season. If it fails, withhold that rank. A secondary comparison may include only systems individually covering at least 90% of each held-out season, with the same 50% and 100-game intersection floor. Select systems by coverage alone. Publish per-system coverage and label the secondary denominator separately.
- Determine source eligibility and joins independently of forecast error. Keep market lines entirely in the evaluation path. Compare margin errors and ATS on an independently reported intersection with accepted game-level closes. Withhold closing-line value when an eligible earlier market price is unavailable.

## League expansion and reporting uncertainty

- Give each league its own teams, games, tuned parameters, and probability calibration. Use the same held-out seasons and evaluation rules. The competition supplies men's Massey ordinals only. The women's model ladder uses its own common game set with no ordinal leaderboard.
- Add optional descriptive 95% confidence intervals by resampling seven-day archive blocks inside each held-out season, with frozen predictions. Retain game counts in each draw, share draws for models scored on the same games, and withhold intervals where block coverage is insufficient. The method accounts for some within-week dependence. Games involving the same teams across weeks can remain dependent, and these intervals do not incorporate model selection or fit uncertainty. [Block bootstrap background](https://doi.org/10.1214/aos/1176347265)

## Acceptance

1. Verify the CSV schema, join identity, coverage, and exclusive day boundary with synthetic regressions before reading the local competition archive.
2. Verify same-day and future outcome changes leave earlier forecasts unchanged. Verify held-out outcomes cannot change fitted parameters or model selection.
3. Measure MAE, RMSE, winner accuracy, Brier and log loss on the paired held-out sample, with sample sizes per season and metric. Report calibration bin counts, market missingness, and uncertainty relative to the 52.4% break-even benchmark where ATS is available.
4. Independently reproduce the result from pinned artifact hashes. Update the README, Pages, and findings with only reported aggregates after review and hosted CI.


## Local run

```sh
python3 -B ncaa_backtest.py private-data/kaggle/march-machine-learning-mania-2026.zip
```

The scorer accepts only the local archive. The aggregate includes no game keys,
raw ranking rows, or snapshots. The primary report keeps the market denominator
empty until a source has an approved close designation and a verified join.

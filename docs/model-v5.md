# Model v5: opponent-adjusted ridge from scores only

`efficiency_model.py` replaces margin Elo with a daily-refit ridge on team net ratings. It is tempo-aware and uses only scores, dates and sites. The live pipeline and the backtest call the same `fit_predict` / `forecast_table` code. Each target day sees only finals from earlier days.

## Results (measured, strict walk-forward, seasons ending 2022–2025)

The game sets match the [season results](season-results.md): regular-season and NCAA tournament games in the archive's detailed-results files. Elo is the published baseline, reproduced on these games: men 9.3464, women 9.9949. Paired differences are v5 minus Elo, so negative values favour v5. Brackets are 95% bootstrap intervals over 7-day blocks resampled within seasons (2,000 draws). The season-block interval resamples only four seasons and is crude.

| League | Games | MAE | RMSE | Brier (home win) | Winner acc. | Elo MAE | MAE − Elo [week blocks] | [season blocks] | Target | Met? |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Men | 22,463 | **8.975** | 11.389 | 0.1805 | 72.1% | 9.346 | −0.371 [−0.424, −0.318] | [−0.426, −0.310] | ≤ 9.05 | Yes |
| Women | 21,560 | **9.624** | 12.203 | 0.1549 | 76.5% | 9.995 | −0.371 [−0.413, −0.329] | [−0.385, −0.357] | ≤ 9.60 | **No, missed by 0.024** |

The published Elo Brier on the same games is 0.1848 for men and 0.1595 for women, from its own calibrated logistic ([season results](season-results.md)). v5 has the lower MAE in every season:

| Season | Men v5 / Elo MAE | Women v5 / Elo MAE |
| --- | --- | --- |
| 2022 | 8.798 / 9.240 | 9.547 / 9.911 |
| 2023 | 9.004 / 9.290 | 9.648 / 10.040 |
| 2024 | 9.048 / 9.428 | 9.709 / 10.061 |
| 2025 | 9.043 / 9.422 | 9.586 / 9.963 |

Reliability of the home-win probability (Normal CDF, sigma fitted on training seasons):

| Bin | Men n | Men forecast / observed | Women n | Women forecast / observed |
| --- | ---: | --- | ---: | --- |
| 0–20% | 1,020 | 13.4% / 13.0% | 2,772 | 10.2% / 10.1% |
| 20–40% | 3,226 | 31.2% / 32.2% | 3,333 | 30.2% / 30.4% |
| 40–60% | 5,439 | 50.5% / 51.3% | 3,907 | 50.3% / 50.1% |
| 60–80% | 6,345 | 70.1% / 69.3% | 4,553 | 70.2% / 69.4% |
| 80–100% | 6,433 | 90.1% / 89.7% | 6,995 | 92.0% / 92.2% |

Total-points MAE is 13.16 for men and 12.80 for women. There is no total baseline to compare against.

## Model

For each target day, `fit_predict` builds the team ratings from the current season's earlier games.

- **Total ridge:** game total = intercept + scoring(home) + scoring(away). The prior is last season's scoring rating × `total_carry`.
- **Margin ridge:** the capped margin (`cap`), multiplied by (league total / game total)^`tempo_alpha`, is fitted on net(home) − net(away), a league home-court term, and a per-team home-court deviation (precision `lam_team_home`, carried across seasons). The forecast is `margin_scale` × net difference + home terms. It is then multiplied by (predicted pairing total / league total)^`tempo_alpha`, so fast pairings get wider margins.
- **Prior:** each team shrinks with precision `lam`, counted in games, toward `carry1` × last season's end rating + `carry2` × the rating from two seasons back. Both are centred, and a missing value falls back to the other season. A team absent last season gets mean `newcomer` and precision `lam_new`. The chain is cut `lookback` = 6 seasons back, which bounds each call to a few solves.
- **Recency:** game weight is exp(−age/`tau`). When `decay_prior` is on, the prior ages like a game played on the season's first day.
- **Win probability:** Φ(margin / σ), where σ = `sigma` × (1 + `sigma_early` × exp(−min games played / `sigma_games`)).

The solver is a Jacobi-preconditioned conjugate gradient, chosen for speed on dense team systems of about 360 dimensions; it is deterministic. The model uses numpy only.

Live inputs are only {season, day, home, away, neutral, home_score, away_score}. `day` may be any ordinal that is consistent within a season, because only differences are used. `fit_predict` raises `ValueError` if any history game falls on or after a target day.

## How parameters were chosen

`python3 -B efficiency_walkforward.py --league L --tune --write` reproduces `model_params.json`.

1. It loads no season after 2021 (`last_season=2021`).
2. It scores walk-forward forecasts on 2013–2021 games: 47,386 men's and 45,749 women's, from the detailed-results set. History comes from all compact finals since 1985 for men and 1998 for women.
3. Starting from `START`, it runs one coordinate pass over `TOTAL_GRID`, minimising total MAE.
4. It runs up to two coordinate passes over `MARGIN_GRID`, minimising margin MAE. It evaluated 52 configurations per league.
5. It fits σ by a Brier grid search on the chosen configuration's training forecasts.

The grids came from exploratory runs on the same 2013–2021 seasons. No 2022–2025 outcome was looked at before the parameters were frozen, and nothing was changed after the test run.

Chosen values on training seasons:

- **Men:** carry 0.9/0.1, lam 5, cap 45, no decay, tempo_alpha 0.5, team home 100, margin_scale 0.9, σ 9.5. Training MAE 8.745, Elo 9.153.
- **Women:** carry 0.9/0.1, lam 4, no cap, tau 100, tempo_alpha 0.5, team home 100, margin_scale 0.95, σ 10.75. Training MAE 9.509, Elo 9.836.

The men's margin_scale of 0.9 lies on its grid edge.

## Ablations (training seasons 2013–2021 only, one change from shipped)

| Change from shipped | Men MAE (shipped 8.745) | Women MAE (shipped 9.509) |
| --- | ---: | ---: |
| No per-team home court | 8.758 | 9.512 |
| No tempo scaling (alpha 0) | 8.746 | 9.513 |
| margin_scale 1.0 | 8.764 | 9.539 |
| carry1 0.7 (weaker carry-over) | 8.792 | 9.544 |
| No two-seasons-back carry | 8.762 | 9.518 |
| Margin cap 35 | 8.757 | 9.579 |
| Recency decay off / on (tau 0 vs 100) | 8.757 with tau 100 | 9.529 with tau 0 |
| Add rest-day and back-to-back terms | 8.748 | 9.515 |
| Untuned starting point (`START`) | 8.795 | 9.688 |

Strong prior-season carry-over and the margin cap and shrink settings move the needle most. Tempo scaling is worth ≤ 0.004. Rest days, Huber IRLS (k = 10–20) and a third prior season each changed MAE by less than 0.005 in exploratory runs, or made it worse. An Elo blend helped by at most 0.001, and a post-hoc median (LAD) margin map did not generalise, so none of these ship.

**Possessions upper bound (report only, not shipped).** Margins were normalised per possession, with a possessions ridge (box-score estimate) in place of the points total. On the test seasons this gave men 8.978 and women 9.618, against 8.975 and 9.624 for the shipped model. Box-score tempo adds about nothing for margin forecasting once game totals are modelled.

## Commands run

```sh
python3 -B ncaa_backtest.py <zip> --league M   # Elo 9.346, site 11.191, n 22,463 (reproduced)
python3 -B ncaa_backtest.py <zip> --league W   # Elo 9.995, site 14.197, n 21,560 (reproduced)
python3 -B efficiency_walkforward.py --league M --tune --archive <extracted dir>   # about 34 min, 5 workers, loaded machine
python3 -B efficiency_walkforward.py --league W --tune --archive <extracted dir>   # about 36 min
python3 -B efficiency_walkforward.py --league M --archive <extracted dir>          # 79 s walk-forward, 116 s total
python3 -B efficiency_walkforward.py --league W --archive <extracted dir>          # 88 s walk-forward, 113 s total
python3 -B -m unittest tests.test_efficiency_model
```

`--archive` accepts the official ZIP or an extracted directory. The default path is `private-data/kaggle/march-machine-learning-mania-2026.zip`. Timings were taken on a shared 16-thread machine under heavy load, with `OPENBLAS_NUM_THREADS=1`.

## Limitations

- The women's target (≤ 9.60) was not met: the result is 9.624. The ablations show no remaining lever from scores-only data that moves training MAE by more than about 0.01.
- Game days stand in for availability, as in the Elo protocol. Secondary-tournament finals (NIT and similar) count as history but are never targets.
- The tests in `tests/test_efficiency_model.py` need numpy. `.github/ci/requirements.txt` does not install it, so CI skips them until numpy is added.
- σ is a single league-wide Normal scale with early-season inflation. It does not model heteroscedasticity by matchup.

# Model v5 / v5.1: opponent-adjusted ridge from scores only

`efficiency_model.py` replaces margin Elo with a daily-refit ridge on team net ratings. It is tempo-aware and uses only scores, dates and sites. The live pipeline and the backtest call the same `fit_predict` / `forecast_table` code. Each target day sees only finals from earlier days.

## Results (measured, strict walk-forward, seasons ending 2022–2025)

The tables in this section measure **v5.1** as tuned, at commit `edbb45a`. The shipped configuration differs in one setting, `prior_decay_tau`, set to 0 afterwards, and scores MAE 8.963 (men) and 9.601 (women); see [Shipped configuration and live-feed check](#shipped-configuration-and-live-feed-check-v51--prior_decay_tau-0). v5.1 adds a conference-regressed prior, a separate prior-decay clock and a median map; see [v5.1 changes](#v51-changes). The game sets match the [season results](season-results.md): regular-season and NCAA tournament games in the archive's detailed-results files. Elo is the published baseline, reproduced on these games: men 9.3464, women 9.9949. Paired differences favour the first-named model when negative. Brackets are 95% bootstrap intervals over 7-day blocks resampled within seasons (2,000 draws). The season-block interval resamples only four seasons and is crude.

| League | Model | Games | MAE | RMSE | Brier (home win) | Winner acc. | MAE − Elo [week blocks] | [season blocks] | Target | Met? |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Men | **v5.1** | 22,463 | **8.961** | 11.375 | 0.1803 | 72.1% | −0.385 [−0.441, −0.327] | [−0.425, −0.315] | ≤ 9.05; ≤ 8.98 and Brier ≤ v5 | Yes |
| Men | v5 | 22,463 | 8.975 | 11.389 | 0.1805 | 72.1% | −0.371 [−0.424, −0.318] | [−0.426, −0.310] | | |
| Women | **v5.1** | 21,560 | **9.602** | 12.214 | 0.1549 | 76.6% | −0.393 [−0.439, −0.347] | [−0.416, −0.376] | ≤ 9.60 | **No, missed by 0.002 (9.6018)** |
| Women | v5 | 21,560 | 9.624 | 12.203 | 0.1549 | 76.5% | −0.371 [−0.413, −0.329] | [−0.385, −0.357] | | |

Paired v5.1 − v5 on the same games:

| League | MAE diff [week blocks] | [season blocks] | Brier diff [week blocks] |
| --- | ---: | ---: | ---: |
| Men | −0.014 [−0.026, −0.001] | [−0.039, +0.011] | −0.00017 [−0.00043, +0.00009] |
| Women | −0.022 [−0.034, −0.010] | [−0.033, −0.008] | −0.00000 [−0.00013, +0.00012] |

Women's RMSE rises by 0.011 and men's falls by 0.014. The median map targets absolute error, not squared error. The published Elo Brier on the same games is 0.1848 for men and 0.1595 for women, from its own calibrated logistic ([season results](season-results.md)). v5.1 beats Elo in every season:

| Season | Men v5.1 / v5 / Elo MAE | Women v5.1 / v5 / Elo MAE |
| --- | --- | --- |
| 2022 | 8.814 / 8.798 / 9.240 | 9.517 / 9.547 / 9.911 |
| 2023 | 9.010 / 9.004 / 9.290 | 9.612 / 9.648 / 10.040 |
| 2024 | 9.004 / 9.048 / 9.428 | 9.688 / 9.709 / 10.061 |
| 2025 | 9.010 / 9.043 / 9.422 | 9.585 / 9.586 / 9.963 |

Women improve over v5 in all four seasons. Men improve in 2024 and 2025 and are slightly worse in 2022 and 2023.

Reliability of the v5.1 home-win probability (Normal CDF of the unmapped margin, sigma fitted on training seasons):

| Bin | Men n | Men forecast / observed | Women n | Women forecast / observed |
| --- | ---: | --- | ---: | --- |
| 0–20% | 1,104 | 12.9% / 14.3% | 2,670 | 10.2% / 9.9% |
| 20–40% | 3,337 | 31.1% / 32.8% | 3,343 | 30.3% / 30.0% |
| 40–60% | 5,355 | 50.5% / 51.5% | 3,916 | 50.3% / 49.3% |
| 60–80% | 6,250 | 70.1% / 69.7% | 4,584 | 70.2% / 69.1% |
| 80–100% | 6,417 | 90.6% / 89.8% | 7,047 | 92.0% / 92.1% |

Total-points MAE is 13.14 for men and 12.78 for women. There is no total baseline to compare against.

**Test-season use.** Aggregate reports: [model-v5.1-results.json](model-v5.1-results.json). The test seasons were evaluated once per league for v5.1, after the parameters were committed at `edbb45a`. The run also reproduced v5 (`59b2455`) on the same games and recorded the unmapped v5.1 margin. A rerun through the CLI gave identical numbers. After these results were seen, one setting, `prior_decay_tau`, was changed on the ESPN feed (see [Shipped configuration and live-feed check](#shipped-configuration-and-live-feed-check-v51--prior_decay_tau-0)). v5.1 was also built after v5's results on these seasons were published.

## Model

For each target day, `fit_predict` builds the team ratings from the current season's earlier games.

- **Total ridge:** game total = intercept + scoring(home) + scoring(away). The prior is last season's scoring rating × `total_carry`.
- **Margin ridge:** the capped margin (`cap`), multiplied by (league total / game total)^`tempo_alpha`, is fitted on net(home) − net(away), a league home-court term, and a per-team home-court deviation (precision `lam_team_home`, carried across seasons). The forecast is `margin_scale` × net difference + home terms. It is then multiplied by (predicted pairing total / league total)^`tempo_alpha`, so fast pairings get wider margins.
- **Prior:** each team shrinks with precision `lam`, counted in games, toward `carry1` × last season's end rating + `carry2` × the rating from two seasons back. Both are centred, and a missing value falls back to the other season. A team absent last season gets mean `newcomer` and precision `lam_new`. The chain is cut `lookback` = 6 seasons back, which bounds each call to a few solves.
- **Recency:** game weight is exp(−age/`tau`). When `decay_prior` is on, the prior ages like a game played on the season's first day.
- **Win probability:** Φ(margin / σ), where σ = `sigma` × (1 + `sigma_early` × exp(−min games played / `sigma_games`)).
- **Conference-regressed prior (v5.1):** after the carry blend, a team's prior net rating moves a fraction `conf_carry` toward last season's mean for its conference. Conferences are inferred from last season's schedule by `schedule_clusters`. Two teams are linked when they met at both home courts and share another such partner, and clusters are the connected components. No conference table is read, so a scores-only live feed is enough. As a diagnostic only, the clusters were compared with the archive's conference labels in four seasons: 2014, 2017, 2019 and 2021. In each cluster, 96–100% of teams share its majority label. The exception is 2014, at 89–90%, following the 2013 realignment.
- **Prior clock (v5.1):** with `prior_decay_tau` set, the prior pseudo-game ages on its own time constant instead of `tau`. Tuning chose 200 days for women (games use 100) and 400 for men (games use 250). The shipped configuration sets it to 0 for both, so the prior ages on `tau`.
- **Median map (v5.1):** the returned margin is f(m), where m is the ridge margin. f is linear in [m, tanh m, and hinges sign(m)·max(|m| − k, 0) at k = 3, 6, 10, 15, 20, 30]. It is fitted by least absolute deviation on training forecasts, so it estimates the conditional median, which is the MAE optimum. Both fitted maps are increasing. Their main effect pushes near-even forecasts about 0.5 points away from zero, because games cannot end tied. The win probability uses the unmapped m.

The solver is a Jacobi-preconditioned conjugate gradient, chosen for speed on dense team systems of about 360 dimensions; it is deterministic. The model uses numpy only.

Live inputs are only {season, day, home, away, neutral, home_score, away_score}. `day` may be any ordinal that is consistent within a season, because only differences are used. `fit_predict` raises `ValueError` if any history game falls on or after a target day.

## How parameters were chosen

`python3 -B efficiency_walkforward.py --league L --tune --start-from v5_params.json --write` produced `model_params.json`, in which `prior_decay_tau` was then set to 0 by hand.

1. It uses only seasons through 2021 (`last_season=2021`).
2. It scores walk-forward forecasts on 2013–2021 games: 47,386 men's and 45,749 women's, from the detailed-results set. History comes from all compact finals since 1985 for men and 1998 for women.
3. Starting from `START`, it runs one coordinate pass over `TOTAL_GRID`, minimising total MAE.
4. It runs up to two coordinate passes over `MARGIN_GRID`, minimising margin MAE. For v5 it evaluated 52 configurations per league.
5. It fits σ by a Brier grid search on the chosen configuration's training forecasts.
6. (v5.1) It fits the median-map coefficients by LAD on the chosen configuration's training margins. It also reports a leave-one-training-season-out MAE for the map.

v5.1 was tuned with `--start-from` set to the v5 parameters at `59b2455`, which were themselves tuned only on 2013–2021. The search then ran its normal totals pass and two margin passes over the grids, now including `conf_carry` (0, 0.1, 0.2) and `prior_decay_tau` (0, 200, 400). A cold start from `START` was also run. It reached a worse training optimum, so it was not chosen. Both comparisons used training seasons only:

| Training 2013–2021 | Women raw MAE | Women mapped, LOSO | Men raw MAE | Men mapped, LOSO |
| --- | ---: | ---: | ---: | ---: |
| v5 (`59b2455`) | 9.5085 | 9.491 (map never shipped) | 8.7447 | 8.738 (map never shipped) |
| v5.1 cold start from `START` | 9.5060 | 9.4903 | 8.7335 | 8.7265 |
| **v5.1 warm start (as tuned)** | **9.4975** | **9.4846** | **8.7313** | **8.7240** |

The grids came from exploratory runs on the same 2013–2021 seasons. The tuning runs used only seasons through 2021. But v5's 2022–2025 results were already published when v5.1 was built, so those seasons are not a blind test of v5.1. The live ledger is. One setting, `prior_decay_tau`, was also changed after the v5.1 test run (see [Shipped configuration and live-feed check](#shipped-configuration-and-live-feed-check-v51--prior_decay_tau-0)).

Chosen values on training seasons:

- **Men:** carry 0.9/0.1, lam 5, cap 45, no decay, tempo_alpha 0.5, team home 100, margin_scale 0.9, σ 9.5. Training MAE 8.745, Elo 9.153.
- **Women:** carry 0.9/0.1, lam 4, no cap, tau 100, tempo_alpha 0.5, team home 100, margin_scale 0.95, σ 10.75. Training MAE 9.509, Elo 9.836.
- **v5.1 men:** as v5, except carry 0.9/0.2, no cap, tau 250, prior_decay_tau 400, conf_carry 0.2 and σ 9.25. Training MAE is 8.731 raw and 8.722 mapped. The LOSO estimate is 8.724.
- **v5.1 women:** as v5, except total_carry 0.6, conf_carry 0.1, prior_decay_tau 200 and σ 10.5. Training MAE is 9.498 raw and 9.481 mapped. The LOSO estimate is 9.485.

The men's margin_scale of 0.9 lies on its grid edge.

## Ablations (training seasons 2013–2021 only, one change from v5)

| Change from v5 | Men MAE (v5 8.745) | Women MAE (v5 9.509) |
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

Strong prior-season carry-over and the margin cap and shrink settings move the needle most. Tempo scaling is worth ≤ 0.004. Rest days, Huber IRLS (k = 10–20) and a third prior season each changed MAE by less than 0.005 in exploratory runs, or made it worse. An Elo blend helped by at most 0.001, so it does not ship. The v5 notes also found that a post-hoc median (LAD) margin map did not generalise. The v5.1 map, with a tanh term and hinges fitted across all nine training seasons, did hold up under leave-one-season-out testing (below).

### v5.1 changes

These ablations use training seasons 2013–2021 only, with one change from v5 at `59b2455` unless noted. They ran in a scratch season-parallel harness that reproduces the v5 training MAE exactly (9.5085 for women, 8.7447 for men).

| Change from v5 | Women MAE (v5 9.5085) | Men MAE (v5 8.7447) | Verdict |
| --- | ---: | ---: | --- |
| conf_carry 0.1 (inferred conferences) | **9.4999** | **8.7393** | ships for women (grid); men ship 0.2 |
| conf_carry 0.2 / 0.35 | 9.5010 / 9.5193 | 8.7396 / – | grid |
| conf_carry 0.2 using the archive's conference table (upper bound) | 9.4981 | – | not shipped; inference loses ≈ 0.002 |
| prior_decay_tau 200 / 400 / ∞ | 9.5057 / 9.5100 / 9.5211 | 8.7447 (men use tau 0) | grid choice, later set to 0 |
| conf_carry 0.1 + prior_decay_tau 200 | 9.4969 | – | |
| Median map on v5 margins (LOSO over 9 seasons) | −0.018 | −0.007 | shipped; women improve in all 9 held-out seasons |
| Median map plus pace, games-played, site or same-conference features | −0.015 to −0.017 | – | no gain over the plain map |
| End-of-season prior fits with tau 0 / 200 instead of 100 | 9.5090 / 9.5072 | – | ≤ 0.001 |
| Per-team linear trend (time-varying rating), precision 20 / 60 | 9.5639 / 9.5170 | – | worse |
| In-season conference effect (hierarchical, archive labels), precision 2 / 6 / 20 | 9.5449 / 9.5257 / 9.5128 | – | worse, even as an upper bound |
| Downweight mismatches (inverse-variance, w ∝ 1/(1 + k(f/20)²)), k 0.5 / 1.5 | 9.5204 / 9.5578 | – | worse |
| 50/50 blend of v5 with any of the variants above | ≥ 9.5071 | – | residual correlation ≥ 0.992 |

Other ideas from the brief:

- **Offense/defence split.** A linear split is a reparameterization of this model. It uses points(home) = μ + o_h − d_a + h/2 and points(away) = μ + o_a − d_h − h/2. Rotating to net = o + d and scoring = o − d turns it into the margin and total ridges here. Isotropic priors on (o, d) become independent priors on the rotated pair. The multiplicative per-possession version is the possessions upper bound below, and it added nothing.
- **Kalman random walk.** It was approximated by the per-team trend and the separate prior clock. A full state-space smoother was not built. The trend result, which got worse as the rating was allowed to move more, gives little reason to expect a random walk to beat the exp(−age/tau) weights.
- **Shrink by games played.** It was tested as map features. They added nothing.
- **Gradient boosting on residuals.** It was not tried, to keep the model numpy-only. The LAD map with schedule features captured no more than the plain map.
- **Public methods.** Massey describes preseason ratings from earlier seasons that fade during the year, and diminishing returns on margin. T-Rank describes 40–80-day recency decay and discounting blowouts between mismatched teams. v5 already has the fading prior and recency. The mismatch discount (inverse-variance row above) and margin caps did not help the women's model. Sources: [Massey method](https://www.masseyratings.com/theory/ls.htm), [T-Rank FAQ](https://adamcwisports.blogspot.com/p/every-possession-counts.html).

**Possessions upper bound (report only, not shipped).** Margins were normalised per possession, with a possessions ridge (box-score estimate) in place of the points total. On the test seasons this gave men 8.978 and women 9.618, against 8.975 and 9.624 for v5. Box-score tempo adds about nothing for margin forecasting once game totals are modelled.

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

v5.1. The v5 parameters were saved from `git show 59b2455:model_params.json`.

```sh
python3 -B efficiency_walkforward.py --league W --tune --start-from v5_params.json --workers 7 --archive <dir> --write   # 15 min
python3 -B efficiency_walkforward.py --league M --tune --start-from v5_params.json --workers 7 --archive <dir> --write   # 15 min
git restore model_params.json   # --write replaced it with the tuned values; this brings back the shipped file (prior_decay_tau 0)
python3 -B efficiency_walkforward.py --league W --archive <dir>   # shipped params: MAE 9.6012, unmapped 9.6174
python3 -B efficiency_walkforward.py --league M --archive <dir>   # shipped params: MAE 8.9626, unmapped 8.9648
```

The two tunes ran at the same time, and their reports were written to `model_params.json` as `--write` stores them. Light-load timings: a full 2022–2025 walk-forward took 5 s per league. One `fit_predict` call with about 60,000 history games (2010 onward) and one target day took 0.2 s. Under heavy machine load (load average about 380) the same call took 5 s.

`--archive` accepts the official ZIP or an extracted directory. The default path is `private-data/kaggle/march-machine-learning-mania-2026.zip`. Timings were taken on a shared 16-thread machine under heavy load, with `OPENBLAS_NUM_THREADS=1`.

## Limitations

- The women's target (≤ 9.60) was not met. The shipped model scores 9.6012 (9.6018 as tuned; v5 scored 9.624). Against v5, the paired interval for v5.1 as tuned excludes zero under both bootstraps, though these seasons were not blind for v5.1. The remaining 0.001 is smaller than the season-to-season noise in the estimate. Tuning toward it on the test seasons would be overfitting, so it was not done. On training data, no further scores-only lever tried here moved women's MAE by more than 0.002.
- The conference inference lags realignment by one season, because it uses last season's schedule. A team that changed conference regresses toward its old conference's mean for one year.
- The median map makes the margin forecast jump about ±1 point across zero (f(±0.5) ≈ ±1.0). The win probability is continuous because it uses the unmapped margin.
- Game days stand in for availability, as in the Elo protocol. Secondary-tournament finals (NIT and similar) count as history but are never targets.
- The tests in `tests/test_efficiency_model.py` need numpy. `.github/ci/requirements.txt` pins it, so CI runs them.
- σ is a single league-wide Normal scale with early-season inflation. It does not model heteroscedasticity by matchup.

## Shipped configuration and live-feed check (v5.1 + prior_decay_tau 0)

`model_params.json` ships v5.1 (conference-regressed prior, median map) with one change made after tuning: `prior_decay_tau` was set to 0 for both leagues. The first walk-forward on the site's own ESPN history (seasons 2025–2026, the live lock rules, frozen parameters) scored women's v5.1 worse than v5 (9.864 vs 9.756). Ablating one setting at a time on that feed isolated `prior_decay_tau`; the median map and conference prior were not the cause. With it at 0, women's feed MAE is 9.732 and men's 9.182 (from 9.214), while the Kaggle test MAE moves from 8.9611 to 8.9626 (men) and from 9.6018 to 9.6012 (women). That single change was chosen on the feed, so it is a selection on 2025–2026 data. The live ledger is the clean holdout.

| Shipped model | Kaggle 2022–2025 MAE (n) | RMSE | Brier | Elo MAE | ESPN feed 2025–2026 MAE (n) | Feed Elo MAE |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| Men | 8.963 (22,463) | 11.376 | 0.1803 | 9.346 | 9.182 (11,478) | 10.360 |
| Women | 9.601 (21,560) | 12.209 | 0.1548 | 9.995 | 9.732 (11,174) | 10.503 |

Men's target (≤ 9.05) is met on Kaggle. Women's target (≤ 9.60) is missed by 0.001. The feed numbers run higher because the ESPN history carries non-D1 opponents, a shorter chain (seasons from 2020) and ESPN's own neutral-site flags.

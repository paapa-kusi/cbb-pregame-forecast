# Season-phase-conditional conformal margin intervals on NCAA Division I (2022–2025)

## What is now known

**Preregistered verdict: negative in both leagues.** Calibrating split-conformal 90% ($\alpha = 0.10$) Margin Elo intervals separately by provably pregame season phase on 2017–2021 residuals fails the preregistered holdout gate on 2022–2025 in both Men's Division I ($n = 22{,}463$) and Women's Division I ($n = 21{,}560$) — but for two distinct, concrete reasons:

1. **Men's Division I — ceiling effect (modest phase heteroskedasticity):** Pooled split conformal already achieved **89.30%** `[88.57%, 90.08%]` on its worst phase (`non_conference`), a shortfall of only **0.70 pp** below 90.0%. Phase conditioning eliminated the entire 0.70 pp shortfall (**90.11%** `[89.38%, 90.84%]`, paired `non_conference` gain **+0.81 pp** `[+0.63, +1.02 pp]`) at **−0.042 pts (−0.11%)** overall width (`39.039` vs. `39.081` pts), and reduced worst-phase shortfall in all four holdout seasons (`−0.67`, `−0.30`, `−0.24`, `−0.75 pp`). It failed the gate because a 0.70 pp baseline shortfall cannot drop by $\ge 1.0$ pp and hits the zero floor in bootstrap resamples ($\Delta S = -0.70\text{ pp}$, 95% CI `[-0.95, 0.00 pp]`).
2. **Women's Division I — large point gain undone in the upper bootstrap tail by small-group risk transfer:** Pooled split conformal severely under-covered `non_conference` at **87.94%** `[86.86%, 89.13%]` (**2.06 pp** shortfall; worst phase in 2,000/2,000 draws) while over-covering `postseason` at **93.24%** `[91.70%, 94.48%]`. Phase conditioning cut the pooled worst-phase shortfall by **−1.95 pp** (`2.06 pp → 0.11 pp`, passing the $\ge 1.0$ pp magnitude threshold), reduced overall mean width by **−0.049 pts (−0.12%)** (`41.375` vs. `41.423` pts), slashed cross-phase coverage disparity from **5.29 pp** to **0.51 pp** (`−4.79 pp`, 95% CI `[-5.40, -1.05 pp]`), and beat pooled in all four seasons (`−1.42`, `−0.94`, `−1.10`, `−1.98 pp`). Yet the paired 95% season-week block bootstrap CI for worst-phase shortfall change crossed zero (**`[-2.17, +0.39 pp]`**; improved in 1,906/2,000 draws, tied in 1, worsened in 93). **In 93 out of 93 (100%) of worsened draws, `postseason` became the new worst phase**: trimming `postseason` width by **−3.30 pts** moved a small, week-clustered group ($n = 1{,}434$, 6.7% of games, 20 week blocks) off its +3.24 pp cushion right onto the 90.0% boundary (`90.10%`, 95% CI `[88.02%, 91.73%]`), where single-season postseason coverage actually dipped to **88.65%** (2023) and **88.70%** (2024).

No blanket conformal coverage guarantee applies across NCAA seasons: consecutive seasons are non-exchangeable (COVID disruptions, roster/transfer churn, conference realignment) and Margin Elo updates sequentially. Near-nominal overall 2022–2025 coverage (Men `90.24%`, Women `90.20%`) is an empirical finding on these four seasons, not a distribution-free guarantee.

---

## Preflight (pinned before holdout)

1. **The one idea:** Replacing a pooled split-conformal margin interval calibrated on frozen 2017–2021 Margin Elo residuals with a Mondrian (season-phase-conditional) split-conformal interval calibrated on those same 2017–2021 residuals reduces the worst-phase empirical coverage shortfall below $1 - \alpha = 0.90$ at comparable overall mean width on NCAA Division I men's and women's 2022–2025 games, without touching 2022–2025 targets or altering the point forecast or win-probability calibrator.
2. **Where the edge is:**
   - *Strongest close work:* Split-conformal regression gives finite-sample marginal coverage $1 - \alpha$ under exchangeability (Papadopoulos et al., 2002, DOI `10.1007/3-540-36755-1_29`; Lei, G'Sell, Rinaldo, Tibshirani, & Wasserman, 2018, *JASA*, DOI `10.1080/01621459.2017.1307116`). Exact covariate-conditional coverage is impossible in finite samples without distributional assumptions (Barber, Candès, Ramdas, & Tibshirani, 2020, *Information and Inference*, DOI `10.1093/imaiai/iaaa017`), motivating finite-partition Mondrian / group-conditional conformal prediction (Vovk, Gammerman, & Shafer, 2005/2022, DOI `10.1007/978-3-031-06649-8`; Romano, Barber, Sabatti, & Candès, 2020, *Harvard Data Science Review*, DOI `10.1162/99608f92.03f00592`; Gibbs, Cherian, & Candès, 2025, *JRSS-B*, DOI `10.1093/jrsssb/qkaf008`), which guarantees $\ge 1 - \alpha$ per group under *within-group exchangeability*. Beyond exchangeability, Barber, Candès, Ramdas, & Tibshirani (2023, *Annals of Statistics*, DOI `10.1214/23-aos2276`) bound coverage loss by total variation drift, showing no blanket guarantee survives temporal shift.
   - *What nobody has shown yet:* Whether **frozen earlier-season (2017–2021)** phase-conditional quantiles transfer across the non-exchangeable 2021→2022–2025 boundary of a walk-forward NCAA Elo model to cut worst-phase undercoverage under dependence-aware resampling, or whether cross-season shift and smaller per-phase calibration/evaluation groups erode the minimax worst-phase gain.
3. **Single result that moves the edge:** One preregistered, dual-league, leak-free evaluation on the exact frozen 2022–2025 holdout universes (`22,463` M, `21,560` W) at commit `85fd23d`, measuring worst-phase shortfall change $\Delta S$ with paired 95% season-week block bootstrap CIs and overall mean width.

---

## Frozen protocol (pinned prior to holdout scoring)

- **Code base & data:** Public commit `85fd23d`; approved local archive `march-machine-learning-mania-2026.zip` (SHA-256 `f22cfbdebc4be247fe7182c9d7e831aed85e60f304d77a25afb7bebc53aa7fb3`). Prototype: [`benchmarks/ncaa_phase_conformal.py`](../../benchmarks/ncaa_phase_conformal.py); unit tests: [`tests/test_ncaa_phase_conformal.py`](../../tests/test_ncaa_phase_conformal.py). No UI or committed evidence files edited.
- **Unchanged frozen point forecast & win-probability calibration:** Exact Margin Elo from [`docs/season-results.md`](../season-results.md) (`elo_k = 0.1`, `elo_carry = 0.75` Men; `elo_k = 0.1`, `elo_carry = 1.0` Women; strictly day-ordered walk-forward). Logistic probability scale fitted strictly on 2017–2021 via `ncaa_scorecard.fit_scorecard` (`scale = 8` in both leagues; `n = 25,713` M, `24,638` W). Holdout Elo MAE, RMSE, Brier, log loss, and winner accuracy reproduce [`docs/season-results.md`](../season-results.md) exactly.
- **Nominal level & nonconformity score:** $\alpha = 0.10$ ($1 - \alpha = 0.90$). Symmetric absolute residual $R_i = |y_i - \hat{y}_i|$ (invariant to A/B team-ID sign orientation). Finite-sample split-conformal quantile $\hat{q} = R_{(k)}$ with exact rational rank $k = \lceil (n_{\text{cal}} + 1)(1 - \alpha) \rceil$ calibrated strictly on 2017–2021 (`0` holdout games seen).
- **Provably pregame structural phase definition:** Built exclusively from season-level `{M,W}TeamConferences.csv` (0 missing, 0 conflicts across 2017–2025) and tournament designations (`{M,W}ConferenceTourneyGames.csv` + `{M,W}NCAATourneyDetailedResults.csv`, 100% matched and 0 cross-conference tournament games):
  - `non_conference`: regular-season games not in `ConferenceTourneyGames` with distinct conferences or independent (`ind`) teams.
  - `conference_regular`: regular-season games not in `ConferenceTourneyGames` between teams sharing a non-`ind` conference.
  - `postseason`: union of conference tournament and NCAA tournament games (combined a priori so every phase has $n_{\text{cal}} \ge 1{,}580$ and $\ge 20$ pooled holdout week blocks, avoiding the tiny 2017–2021 NCAA-only cell where 2020 was cancelled).
  - *Provenance limit:* Conference membership is set preseason and tournament status is known before tipoff, though the Kaggle archive carries season tables without historical publication timestamps.
- **Baseline vs. candidate:** Pooled split-conformal interval $[\hat{y}_i - \hat{q}_{\text{pool}}, \hat{y}_i + \hat{q}_{\text{pool}}]$ (width $2\hat{q}_{\text{pool}}$) vs. phase-conditional Mondrian interval $[\hat{y}_i - \hat{q}_{g(i)}, \hat{y}_i + \hat{q}_{g(i)}]$ (width $2\hat{q}_{g(i)}$).
- **Dependence-aware intervals:** Same seeded 7-day season-week block bootstrap as `ncaa_scorecard.py` (`BOOTSTRAP_B = 2,000`, seed `20261207`, stratified by season, shared common draws across methods and phases; withheld when a slice has $< 8$ nonempty week blocks, e.g., single-season `postseason` with 5–7 weeks). Accounts for within-week dependence with fixed forecasts and fixed 2017–2021 quantiles; does not capture cross-week team dependence or calibration-quantile estimation variance.
- **Preregistered success criterion (per league on 2022–2025):** Pass requires all four: (1) worst-phase shortfall $S_m = \max_g \max(0, 0.90 - \hat{c}_{m,g})$ drops by $\Delta S = S_{\text{phase}} - S_{\text{pool}} \le -0.010$ ($\ge 1.0$ pp); (2) paired 95% season-week block bootstrap CI for $\Delta S$ has upper bound $< 0$; (3) overall mean width inflates by at most $+2.0\%$ ($\bar{W}_{\text{phase}} \le 1.02\,\bar{W}_{\text{pool}}$); (4) overall coverage $\ge 0.890$ or $\ge$ pooled overall coverage.

---

## Frozen calibration summary (2017–2021)

| League | Phase | Cal $n$ | Cal Elo MAE | Cal Elo RMSE | Quantile $\hat{q}$ (pts) | Interval width $2\hat{q}$ (pts) | Width vs. pooled |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Men (`M`) | Pooled | 25,713 | 9.332 | 11.832 | 19.541 | 39.081 | 0.000 |
| Men (`M`) | `non_conference` | 9,017 | 9.589 | 12.204 | 20.074 | 40.147 | +1.066 |
| Men (`M`) | `conference_regular` | 15,113 | 9.229 | 11.675 | 19.239 | 38.478 | −0.603 |
| Men (`M`) | `postseason` | 1,583 | 8.847 | 11.161 | 19.041 | 38.082 | −0.999 |
| Women (`W`) | Pooled | 24,638 | 10.010 | 12.627 | 20.712 | 41.423 | 0.000 |
| Women (`W`) | `non_conference` | 8,459 | 10.645 | 13.436 | 21.972 | 43.944 | +2.520 |
| Women (`W`) | `conference_regular` | 14,599 | 9.703 | 12.218 | 20.109 | 40.218 | −1.205 |
| Women (`W`) | `postseason` | 1,580 | 9.453 | 11.853 | 19.064 | 38.128 | −3.296 |

Women's 2017–2021 phase quantile spread (`21.972 − 19.064 = 2.908` pts; `5.816` pts full width) is nearly three times Men's (`20.074 − 19.041 = 1.033` pts; `2.065` pts full width).

---

## Holdout results (2022–2025)

### Headline worst-phase and width scorecard

| League | $n$ | Pooled worst phase & shortfall [95% CI] | Phase-cond worst phase & shortfall [95% CI] | $\Delta S$ [95% CI] | Mean width pooled → phase ($\Delta$) | Cross-phase range pooled → phase [$\Delta$ 95% CI] | Gate |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| Men (`M`) | 22,463 | `non_conference` 0.70 pp `[0.00, 1.43]` | `non_conference` 0.00 pp `[0.00, 0.66]` | **−0.70 pp** `[-0.95, 0.00]` | 39.081 → 39.039 (−0.11%) | 2.57 → 1.22 pp `[-1.68, -0.37]` | **Fail** ($\Delta S > -1$ pp, CI hits 0) |
| Women (`W`) | 21,560 | `non_conference` 2.06 pp `[0.86, 3.14]` | `non_conference` 0.11 pp `[0.00, 1.98]` | **−1.95 pp** `[-2.17, +0.39]` | 41.423 → 41.375 (−0.12%) | 5.29 → 0.51 pp `[-5.40, -1.05]` | **Fail** (CI upper +0.39 pp) |

### Pooled 2022–2025 by league and phase (with unchanged win-probability context)

| League | Slice | $n$ (blocks) | Pooled cov [95% CI] | Phase-cond cov [95% CI] | Paired $\Delta$ cov [95% CI] | Width pool / phase | Elo MAE / RMSE | Win prob Brier / LogLoss / Acc |
| --- | --- | ---: | --- | --- | --- | --- | --- | --- |
| Men (`M`) | **All 2022–25** | 22,463 (90) | 90.31% `[89.88, 90.73]` | 90.24% `[89.86, 90.63]` | −0.07 pp `[-0.25, +0.11]` | 39.08 / 39.04 | 9.346 / 11.816 | 0.1848 / 0.5453 / 71.5% |
| Men (`M`) | `non_conference` | 7,895 (54) | 89.30% `[88.57, 90.08]` | 90.11% `[89.38, 90.84]` | +0.81 pp `[+0.63, +1.02]` | 39.08 / 40.15 | 9.594 / 12.193 | 0.1621 / 0.4885 / 75.4% |
| Men (`M`) | `conference_regular` | 13,092 (60) | 90.74% `[90.31, 91.20]` | 90.19% `[89.74, 90.66]` | −0.55 pp `[-0.70, -0.41]` | 39.08 / 38.48 | 9.246 / 11.652 | 0.1976 / 0.5773 / 69.4% |
| Men (`M`) | `postseason` | 1,476 (25) | 91.87% `[90.48, 92.98]` | 91.33% `[89.89, 92.49]` | −0.54 pp `[-0.88, -0.22]` | 39.08 / 38.08 | 8.910 / 11.200 | 0.1921 / 0.5654 / 69.7% |
| Women (`W`) | **All 2022–25** | 21,560 (86) | 90.26% `[89.59, 90.89]` | 90.20% `[89.73, 90.66]` | −0.06 pp `[-0.42, +0.32]` | 41.42 / 41.37 | 9.995 / 12.637 | 0.1595 / 0.4792 / 75.8% |
| Women (`W`) | `non_conference` | 7,497 (53) | 87.94% `[86.86, 89.13]` | 89.89% `[88.87, 90.96]` | +1.95 pp `[+1.67, +2.20]` | 41.42 / 43.94 | 10.695 / 13.540 | 0.1413 / 0.4293 / 79.0% |
| Women (`W`) | `conference_regular` | 12,629 (61) | 91.29% `[90.83, 91.74]` | 90.40% `[89.95, 90.83]` | −0.89 pp `[-1.06, -0.74]` | 41.42 / 40.22 | 9.658 / 12.176 | 0.1695 / 0.5065 / 74.1% |
| Women (`W`) | `postseason` | 1,434 (20) | 93.24% `[91.70, 94.48]` | 90.10% `[88.02, 91.73]` | −3.14 pp `[-4.21, -2.25]` | 41.42 / 38.13 | 9.302 / 11.696 | 0.1673 / 0.5000 / 74.1% |

Note the probability/margin contrast: `non_conference` has the **lowest Brier score** (most predictable game winners due to large early-season talent mismatches) yet the **highest margin MAE and widest residual tails** (blowout variance plus stale preseason Elo ratings).

### Per-season breakdown (2022–2025)

Single-season `postseason` week-block CIs are withheld (`< 8` nonempty week blocks per season: 6–7 weeks Men, 5 weeks Women).

#### Men's Division I by season and phase

| Season | Slice | $n$ (blocks) | Pooled cov [95% CI] | Phase-cond cov [95% CI] | Width pool / phase | Elo MAE | Brier | Season $\Delta S$ |
| --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: |
| 2022 | All | 5,412 (22) | 90.30% `[89.47, 91.08]` | 90.39% `[89.63, 91.15]` | 39.08 / 39.02 | 9.240 | 0.1848 | −0.67 pp |
| 2022 | `non_conference` | 1,847 (12) | 89.33% `[87.91, 90.97]` | 90.31% `[88.74, 92.15]` | 39.08 / 40.15 | 9.451 | 0.1602 | |
| 2022 | `conference_regular` | 3,197 (15) | 90.71% `[89.88, 91.54]` | 90.30% `[89.41, 91.20]` | 39.08 / 38.48 | 9.183 | 0.1985 | |
| 2022 | `postseason` | 368 (6) | 91.58% (withheld) | 91.58% (withheld) | 39.08 / 38.08 | 8.675 | 0.1898 | |
| 2023 | All | 5,669 (22) | 90.83% `[90.00, 91.54]` | 90.77% `[90.11, 91.37]` | 39.08 / 39.04 | 9.290 | 0.1871 | −0.30 pp |
| 2023 | `non_conference` | 2,009 (16) | 89.70% `[88.44, 90.90]` | 90.54% `[89.32, 91.79]` | 39.08 / 40.15 | 9.630 | 0.1661 | |
| 2023 | `conference_regular` | 3,288 (15) | 91.45% `[90.49, 92.38]` | 90.94% `[90.11, 91.66]` | 39.08 / 38.48 | 9.122 | 0.1999 | |
| 2023 | `postseason` | 372 (6) | 91.40% (withheld) | 90.59% (withheld) | 39.08 / 38.08 | 8.942 | 0.1872 | |
| 2024 | All | 5,674 (23) | 90.11% `[89.23, 90.90]` | 90.01% `[89.19, 90.78]` | 39.08 / 39.05 | 9.428 | 0.1861 | −0.24 pp |
| 2024 | `non_conference` | 2,044 (14) | 89.58% `[87.68, 91.34]` | 90.26% `[88.55, 91.81]` | 39.08 / 40.15 | 9.490 | 0.1625 | |
| 2024 | `conference_regular` | 3,261 (15) | 90.37% `[89.43, 91.18]` | 89.82% `[88.80, 90.68]` | 39.08 / 38.48 | 9.359 | 0.1978 | |
| 2024 | `postseason` | 369 (6) | 90.79% (withheld) | 90.24% (withheld) | 39.08 / 38.08 | 9.689 | 0.2135 | |
| 2025 | All | 5,708 (23) | 90.00% `[89.02, 90.94]` | 89.79% `[88.94, 90.60]` | 39.08 / 39.04 | 9.422 | 0.1812 | −0.75 pp |
| 2025 | `non_conference` | 1,995 (12) | 88.57% `[87.07, 90.06]` | 89.32% `[87.89, 90.68]` | 39.08 / 40.15 | 9.797 | 0.1595 | |
| 2025 | `conference_regular` | 3,346 (15) | 90.44% `[89.30, 91.41]` | 89.72% `[88.45, 90.72]` | 39.08 / 38.48 | 9.319 | 0.1944 | |
| 2025 | `postseason` | 367 (7) | 93.73% (withheld) | 92.92% (withheld) | 39.08 / 38.08 | 8.330 | 0.1779 | |

#### Women's Division I by season and phase

| Season | Slice | $n$ (blocks) | Pooled cov [95% CI] | Phase-cond cov [95% CI] | Width pool / phase | Elo MAE | Brier | Season $\Delta S$ |
| --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: |
| 2022 | All | 5,127 (21) | 90.89% `[89.40, 92.05]` | 90.99% `[89.82, 91.88]` | 41.42 / 41.32 | 9.911 | 0.1619 | −1.42 pp |
| 2022 | `non_conference` | 1,716 (12) | 88.58% `[85.56, 91.20]` | 90.56% `[87.45, 92.91]` | 41.42 / 43.94 | 10.571 | 0.1492 | |
| 2022 | `conference_regular` | 3,045 (16) | 91.79% `[91.00, 92.35]` | 91.10% `[90.35, 91.64]` | 41.42 / 40.22 | 9.638 | 0.1685 | |
| 2022 | `postseason` | 366 (5) | 94.26% (withheld) | 92.08% (withheld) | 41.42 / 38.13 | 9.089 | 0.1673 | |
| 2023 | All | 5,441 (21) | 90.02% `[88.53, 91.34]` | 89.98% `[89.05, 90.86]` | 41.42 / 41.37 | 10.040 | 0.1616 | −0.94 pp |
| 2023 | `non_conference` | 1,895 (16) | 87.70% `[85.15, 90.56]` | 89.92% `[87.76, 92.16]` | 41.42 / 43.94 | 10.755 | 0.1358 | |
| 2023 | `conference_regular` | 3,176 (16) | 91.18% `[90.17, 92.42]` | 90.18% `[89.23, 91.20]` | 41.42 / 40.22 | 9.660 | 0.1746 | |
| 2023 | `postseason` | 370 (5) | 91.89% (withheld) | 88.65% (withheld) | 41.42 / 38.13 | 9.637 | 0.1819 | |
| 2024 | All | 5,481 (22) | 89.95% `[88.65, 91.06]` | 89.64% `[88.86, 90.36]` | 41.42 / 41.42 | 10.061 | 0.1601 | −1.10 pp |
| 2024 | `non_conference` | 1,967 (13) | 87.60% `[85.83, 89.83]` | 89.22% `[87.92, 90.94]` | 41.42 / 43.94 | 10.740 | 0.1425 | |
| 2024 | `conference_regular` | 3,169 (15) | 91.01% `[90.12, 91.87]` | 90.00% `[89.12, 90.87]` | 41.42 / 40.22 | 9.731 | 0.1709 | |
| 2024 | `postseason` | 345 (5) | 93.62% (withheld) | 88.70% (withheld) | 41.42 / 38.13 | 9.213 | 0.1616 | |
| 2025 | All | 5,511 (22) | 90.20% `[88.84, 91.31]` | 90.24% `[89.16, 91.12]` | 41.42 / 41.38 | 9.963 | 0.1547 | −1.98 pp |
| 2025 | `non_conference` | 1,919 (12) | 87.96% `[85.80, 90.06]` | 89.94% `[87.74, 92.05]` | 41.42 / 43.94 | 10.700 | 0.1385 | |
| 2025 | `conference_regular` | 3,239 (14) | 91.20% `[90.25, 92.14]` | 90.34% `[89.30, 91.40]` | 41.42 / 40.22 | 9.603 | 0.1640 | |
| 2025 | `postseason` | 353 (5) | 93.20% (withheld) | 90.93% (withheld) | 41.42 / 38.13 | 9.261 | 0.1576 | |

---

## Mechanism behind the Women's 95% CI failure

Why did Women's phase-conditional conformal reduce worst-phase shortfall by **−1.95 pp** in point estimate (and in 4/4 seasons) yet still produce a 95% CI upper bound of **+0.39 pp**?

- Across the 2,000 shared week-block resamples, pooled conformal's worst phase was `non_conference` in **2,000/2,000** draws.
- Under phase-conditional conformal, the worst phase shifted across draws: `non_conference` (979 draws), `postseason` (846 draws), `conference_regular` (175 draws).
- In the **93/2,000 (4.7%)** draws where phase-conditional worst-phase shortfall exceeded pooled worst-phase shortfall, **`postseason` was the worst phase in all 93/93 (100%) draws**.
- Because Mondrian split conformal targets the *same* nominal $\alpha = 0.10$ on every phase regardless of group size, it trims `postseason` width by **−3.30 pts** down to `38.13` pts. That strips a +3.24 pp buffer from the smallest, most week-clustered subgroup ($n = 1{,}434$, 20 week blocks), leaving its empirical coverage centered at `90.10%` with a 3.7 pp-wide 95% CI (`[88.02%, 91.73%]`) — and causing realized single-season dips to `88.65%` (2023) and `88.70%` (2024).

This identifies an actionable boundary of plain earlier-season Mondrian conformal prediction under a minimax worst-group criterion: equalizing expected group coverage at nominal $1 - \alpha$ across heavily imbalanced subgroups equalizes means while leaving the smallest subgroup with the widest sampling/cluster variance below $1 - \alpha$.

---

## Reproduce

Run from a checkout at base commit `85fd23d` (with this research patch applied) and the approved local archive:

```sh
python3.13 -B -m unittest tests/test_ncaa_phase_conformal.py -v
python3.13 -B -m unittest discover -s tests
python3.13 -B benchmarks/ncaa_phase_conformal.py private-data/kaggle/march-machine-learning-mania-2026.zip --league M
python3.13 -B benchmarks/ncaa_phase_conformal.py private-data/kaggle/march-machine-learning-mania-2026.zip --league W
```

Observed local wall times (Python 3.13.5, local CPU): unit tests `0.64 s` (4/4 passing; full suite 220/220 passing in `61.84 s`), Men's run `12.31 s`, Women's run `9.11 s`.

---

## Limits and parked next steps

- **Limits:** (1) Archive game days and season conference/tournament tables lack historical publication timestamps. (2) Seven-day season-week block bootstrap captures within-week dependence with fixed forecasts and fixed 2017–2021 quantiles; it ignores cross-week team dependence and finite-sample calibration quantile uncertainty (which would widen CIs further, reinforcing the negative gate verdict). (3) The 2022–2025 seasons were already examined in the published model ladder; any follow-up design must reserve unseen future seasons (2026+) for confirmation. (4) No closing-line spread comparator is available in the archive.
- **Parked tangents (not chased here):**
  - Variance-aware / shrunk Mondrian allocation (e.g., applying a finite-sample lower-bound buffer to small groups or pooling `conference_regular` + `postseason` while keeping `non_conference` separate) tested prospectively on 2026+ seasons.
  - Normalized (locally weighted / scale-score) conformal residuals conditioned on pregame Elo spread magnitude or games-played count.
  - Online adaptive conformal inference (Gibbs & Candès, 2021) within a season, which deliberately relaxes the frozen-quantile constraint tested here.

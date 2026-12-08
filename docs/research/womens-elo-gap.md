# Is the women’s Elo edge a matchup-mix effect?

**Answer: neither explanation wins on its own.** On the frozen 2022–2025 holdouts, Elo beats adjusted efficiency by 0.599 more MAE points in women’s games than in men’s. Both the matchup-mix (composition) term and the within-type term are clearly positive. The registered decision rule is **inconclusive**, though. In the primary analysis, composition explains **57%** of the gap, with a 95% interval of **46–66%** that crosses one half. Across the three preregistered sensitivities, the share ranges from 34% to 68%, depending on how finely the extreme tail is binned and which model defines a mismatch. What is clear is *where* the gap sits. Almost all of it comes from heavy pregame mismatches, which make up 31% of women’s holdout games and 11% of men’s. This is a descriptive association, not a causal finding.

The design, code and tests below were committed in `3a624fa` before any holdout outcome was read. The registration text at the end is unchanged. Results were computed once, with no retuning.

## Results

Run on the approved local archive (SHA-256 `f22cfbdebc4be247fe7182c9d7e831aed85e60f304d77a25afb7bebc53aa7fb3`) on local CPU. Python 3.13.5 took 197.93 s of wall time for both leagues and all four analyses. Output is aggregate JSON only.

**Reproduction gate: passed.** The replay matched the published holdout games and MAEs to three decimals:

| League | Games | Elo MAE | Efficiency MAE | Mean advantage (Elo better) |
| --- | ---: | ---: | ---: | ---: |
| Men | 22,463 | 9.346 | 9.624 | 0.278 |
| Women | 21,560 | 9.995 | 10.871 | 0.876 |
| **Women − men** | | | | **0.599** |

**Decomposition.** All values are MAE points. Brackets show 95% percentile intervals from 2,000 paired season-week draws, using 90 blocks. No draw had an empty support type or a nonpositive gap.

| Analysis | Types on support | Off-support games (M / W) | Gap | Composition | Within-type | Composition share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Primary:** Elo gap sextiles × venue | 18 / 18 | 0 / 0 | 0.599 [0.405, 0.816] | 0.342 [0.205, 0.501] | 0.257 [0.170, 0.348] | **0.571 [0.461, 0.664]** |
| Sextiles, venue pooled | 6 / 6 | 0 / 0 | 0.599 [0.405, 0.816] | 0.345 [0.191, 0.523] | 0.254 [0.174, 0.338] | 0.576 [0.440, 0.685] |
| Model-neutral strength × venue | 18 / 18 | 0 / 0 | 0.599 [0.405, 0.816] | 0.205 [0.122, 0.307] | 0.393 [0.265, 0.530] | 0.343 [0.273, 0.419] |
| Elo gap deciles × venue | 29 / 30 | 64 / 313 | 0.586 [0.391, 0.805] | 0.399 [0.232, 0.592] | 0.188 [0.113, 0.267] | 0.680 [0.544, 0.797] |

The training-only sextile cut points for the absolute Elo rating gap were 1.84, 3.85, 6.15, 9.04 and 13.31 points. The model-neutral cuts were 1.58, 3.28, 5.26, 7.71 and 11.33. One decile cell, the top decile on a neutral court, failed the 100-game floor in at least one league.

**Registered verdict: inconclusive, not robust.** The primary interval includes 0.5, and the sensitivity point estimates fall on both sides of it. The composition-explains-most hypothesis is **not falsified** under the registered rule, because the upper bound is not below 0.5. It is not supported either. Season point estimates of the primary share were stable at 0.561, 0.568, 0.547 and 0.592 for 2022–2025, so the instability comes from the stratifier rather than any single season.

**Where the gap sits.** These per-bin rows come from the primary sextiles with venue pooled. They are descriptive point estimates without intervals.

| Elo rating-gap bin (points) | Men’s games | Women’s games | Men’s share | Women’s share | Men’s advantage | Women’s advantage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| < 1.84 | 4,054 | 2,505 | 0.180 | 0.116 | 0.041 | 0.072 |
| 1.84–3.85 | 4,179 | 2,690 | 0.186 | 0.125 | 0.116 | 0.103 |
| 3.85–6.15 | 4,114 | 2,716 | 0.183 | 0.126 | 0.113 | 0.097 |
| 6.15–9.04 | 4,041 | 3,169 | 0.180 | 0.147 | 0.203 | 0.148 |
| 9.04–13.31 | 3,545 | 3,776 | 0.158 | 0.175 | 0.347 | 0.394 |
| ≥ 13.31 | 2,530 | 6,704 | 0.113 | **0.311** | 1.216 | **2.419** |

In the five lower bins, the per-type advantages are similar across leagues, within about 0.06 points. The top bin carries about 0.75 of women’s 0.876-point mean advantage and about 0.14 of men’s 0.278. Within that bin, women’s Elo advantage is about twice the men’s. This explains why the split is unstable. The top bin is open-ended, and women’s games inside it are more extreme. Finer deciles reassign part of the within-type term to composition. Defining mismatch by the mean of Elo and efficiency rating gaps reassigns it the other way. The interval question is therefore not “mix or within” over the whole season. It is how the two models behave in the tail of heavy pregame mismatches, and that tail is much heavier for women.

## What this does not show

- It does not show *why* Elo does better in lopsided games. Candidate mechanisms include efficiency’s per-season reset, its multiplicative pace scaling and blowout behavior. None was tested.
- Every stratifier here is a model output. The primary stratifier uses Elo’s own rating gap, and the model-neutral one includes efficiency’s. Conditioning on a forecast’s magnitude can favor or penalize that forecast. Their disagreement is the main limitation, and the registered sensitivity exposed it.
- The 2022–2025 seasons had already been used in the published ladder and ablations, so this is not an unseen-data test. Week-block intervals keep forecasts fixed. They ignore dependence across weeks and parameter-selection uncertainty.
- Archive day numbers stand in for information timing, as in the parent backtest.

## Next layer, parked

1. Stratify by a mismatch measure that neither compared model produces, such as prior-season final ratings frozen at season start, and repeat the registered split.
2. Within the ≥13.3-point tail only, split by season week. This would test whether efficiency’s early-season reset explains women’s larger tail advantage.
3. Confirm on 2026 games once they are outside the archive-assembly season.

## Reproduce

```sh
git show 3a624fa:docs/research/womens-elo-gap.md   # registration as committed before outcomes
python3.13 -B -m unittest tests.test_womens_elo_gap -v
python3.13 -B benchmarks/womens_elo_gap.py private-data/kaggle/march-machine-learning-mania-2026.zip > /tmp/womens-elo-gap.json
```

The checked-in aggregate output is [womens-elo-gap.json](womens-elo-gap.json).

---

## Registration record (verbatim from `3a624fa`)

Status: **design registered, not yet run.** This section was committed before any 2022–2025 outcome was read by this analysis. Results follow in a later commit and must not change this section.

## The one idea

On the frozen 2022–2025 holdouts, margin Elo beats adjusted efficiency by **0.876 MAE points** for women (10.871 − 9.995) but only **0.278** for men (9.624 − 9.346), from [the published season results](../season-results.md). The gap between those advantages is about **0.60 points**. Women’s Division I is known to have more lopsided pregame matchups. This note asks one question: **how much of the 0.60-point league gap is due to women playing a different mix of pregame mismatch types, and how much remains when men and women are compared within the same type?**

## Preflight

1. **One idea in one sentence.** Split the women-minus-men gap in mean paired advantage, |efficiency error| − |Elo error|, into a composition term and a within-type term over fixed pregame mismatch types.
2. **Where the edge is.** Known: the published league ladders, the paired ablations (a 0.25 efficiency blend helps women by 0.060 points and men by 0.013), and the standard rate-decomposition method of [Kitagawa (1955)](https://doi.org/10.1080/01621459.1955.10501299), and its multi-factor generalization by [Das Gupta (1993)](https://www.census.gov/library/publications/1993/demo/p23-186.html). The same composition-versus-coefficients logic underlies the Oaxaca–Blinder wage decomposition. In sports, [Lopez, Matthews and Baumer (2018)](https://doi.org/10.1214/18-AOAS1165) compare leagues by how often the better team wins. [Kovalchik (2016)](https://doi.org/10.1515/jqas-2015-0059) compares Elo with alternative tennis forecasters. Neither decomposes a forecast-error advantage between two leagues into matchup mix and within-matchup performance. This project has not done so either.
3. **The result that moves it.** A composition share of the on-support gap with a paired block interval that sits clearly above or below one half. Either outcome is informative. Above one half would mean the women’s edge mostly reflects schedule mix. Below one half would mean Elo is relatively better on women’s games even in comparable matchups.

## Registered design

- **Data.** The approved local archive `march-machine-learning-mania-2026.zip` (SHA-256 `f22cfbde…a7fb3`). Each league uses its primary game set, the published frozen settings (men: rate 0.1, carry 0.75, ridge 5; women: rate 0.1, carry 1.0, ridge 5) and the same prior-day venue estimate. No setting is fitted or retuned here.
- **Gate.** The replay must reproduce the published holdout game counts and both MAEs to three decimals in each league (men 22,463 games, 9.346 and 9.624; women 21,560, 9.995 and 10.871). Otherwise the script withholds every result.
- **Per-game advantage.** d = |efficiency forecast − final margin| − |Elo forecast − final margin|. Positive favors Elo. Each league mean equals the published MAE difference.
- **Mismatch type.** Pregame only.
  - *Magnitude:* the absolute pregame Elo **rating** gap, excluding the shared venue term. It is assigned to one of six bins. The cut points are the pooled sextiles of this gap over both leagues’ training games (seasons before 2017). Holdout games and outcomes do not affect the cut points.
  - *Venue:* neutral site, rating favorite at home, or rating favorite away. With a zero rating gap at a true home venue, the home side is the nominal favorite.
  - The primary analysis therefore has 6 × 3 = 18 types.
- **Common support.** Keep a type only if it has at least 100 holdout games in **each** league. This uses counts, not outcomes. Off-support game counts are reported. The full-sample gap is reported next to the on-support gap.
- **Decomposition.** Let w be a league’s type shares and a its mean advantage per type on common support. The symmetric Kitagawa split is
  gap = Σ (w_W − w_M)(a_W + a_M)/2 **[composition]** + Σ (w_W + w_M)/2 · (a_W − a_M) **[within-type]**, with exact additivity.
- **Uncertainty.** Use 2,000 seeded draws (seed 20261208) that resample seven-day archive weeks with replacement within each season. Each drawn week contributes **both** leagues’ games, so the draws are paired across leagues. Men’s and women’s archive day zeros are identical for every season from 2010 to 2025. Report percentile 95% intervals for gap, composition, within-type and composition share. Forecasts stay fixed. Draws in which a support type is empty in either league are dropped and counted.
- **Decision rule, primary analysis only.** If the composition share is at least 0.5 and its interval lower bound is above 0.5, the label is *mostly composition*. If the share is below 0.5 and its interval upper bound is below 0.5, the label is *mostly within-type*. Otherwise it is *inconclusive*. The composition hypothesis is **falsified** if the upper bound is below 0.5. A label is *robust* only if all three sensitivity point estimates fall on the same side of 0.5.
- **Sensitivities, fixed in advance.** Use exactly these three:
  1. Magnitude bins only, with venue pooled.
  2. A model-neutral strength measure: the mean of the absolute Elo and efficiency rating gaps, with its own training sextiles. This checks that stratifying on Elo’s own forecast does not drive the result.
  3. Ten magnitude deciles crossed with venue, which tests for residual composition inside coarse bins.
  Also report season-by-season point estimates.
- **Interpretation.** This is a descriptive association on observational, already-published holdout seasons. It is not causal. Mismatch type is a proxy, and many matchup features vary with it.

## Reproduce

```sh
python3.13 -B -m unittest tests.test_womens_elo_gap -v
python3.13 -B benchmarks/womens_elo_gap.py private-data/kaggle/march-machine-learning-mania-2026.zip
```

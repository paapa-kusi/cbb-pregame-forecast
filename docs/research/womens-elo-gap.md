# Is the women’s Elo edge a matchup-mix effect?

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

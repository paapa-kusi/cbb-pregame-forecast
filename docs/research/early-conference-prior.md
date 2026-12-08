# Does conference-centered preseason Elo close the early men's panel gap?

**Carry already beat the panel on the opening six weeks' common games.** Across 4,900 matched men's games in 2022–2025, the model-minus-panel gap in mean absolute error (MAE) was −0.213 points for carry and −0.252 for conference-centered carry. The incremental change was small, −0.039 points versus carry, with a descriptive 95% paired interval of [−0.0775, +0.0009]. The observed result supports keeping the prior as a research candidate.

## Measured retrospective results

All three MAEs in a row use exactly the games in the common column. The final column drops the named season from the pooled common set and recomputes candidate minus carry on the remaining games. Lower MAE is better.

| Season ending | All early | Common | Carry MAE | Conference MAE | Panel MAE | Conference − carry | Change with season omitted |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022 | 1,568 | 1,116 | 9.241 | 9.233 | 9.387 | −0.007 | −0.048 |
| 2023 | 1,631 | 1,185 | 9.693 | 9.683 | 9.826 | −0.010 | −0.048 |
| 2024 | 1,734 | 1,302 | 9.307 | 9.271 | 9.579 | −0.037 | −0.039 |
| 2025 | 1,731 | 1,297 | 9.690 | 9.597 | 9.975 | −0.094 | −0.019 |
| **Pooled** | **6,664** | **4,900** | **9.487** | **9.448** | **9.700** | **−0.039** | — |

The candidate improved each season's point estimate. Dropping 2025 roughly halved its pooled improvement. The interval resamples 18 nonempty seven-day blocks across four seasons, stratified by season. It uses 2,000 draws with seed 20261207 and fixed fitted parameters. It includes zero.

The 4,900 common games span archive days 10–41. Of the 1,764 early games outside that common set, 1,508 were in the first two archive weeks. On all 6,664 early games, carry MAE was 9.695 and conference-centered MAE was 9.595. Subtracting common-set error totals shows that conference centering saved 0.270 points per game on the 1,764 games outside the panel comparison.

On 5,964 early training games, weights 0, 0.5 and 1 had MAEs of 9.323, 9.228 and 9.181 points respectively. The training choice of 1 directed the full 25% regression weight to eligible peers. The other 75% stayed on the team's own rating. The next test is to freeze that formula and score its first six weeks on an unused men's season when a complete, approved archive is available.

## Preflight and frozen design

1. **Idea.** Route part of the men's Elo offseason regression toward the team's previous conference peers' final rating and measure early margin error against the published five-system panel.
2. **Closest result.** Ken Pomeroy's 2015 preseason system already pulled outlying teams toward their conference mean within a richer forecast using several seasons and budget information. The incremental question here is how much this mechanism alone contributes to the published 75% carry Elo on the same early games as the frozen ordinal panel. The earlier product ablation tested team carry across the whole season. [Pomeroy, October 28, 2014](https://kenpom.com/blog/preseason-ratings-2015/) · [Product ablations](../model-ablations.md)
3. **Deciding result.** If the composite beats carry on the common set, lower pooled MAE for the candidate than carry reduces the signed deficit. Report both signed gaps (model minus panel), the paired candidate minus carry difference with a season-stratified week bootstrap interval, and each season and leave-one-season-out difference. A zero-crossing interval or sign changes limit the evidence. If carry already leads, report that the assumed deficit was absent.

The design was recorded at `fa7c547` on product revision `85fd23d8ceb0bd3241e2fd27668b50ec0e69e89d`. The freeze covered the design text. The scorer first appeared in the results commit. Local Git and file timestamps are the available evidence for execution order. Published whole-season results were already known. Use men's detailed-results days 0–41 inclusive (the opening six archive weeks). Train the conference weight on all early games in 2013–2016, minimizing pooled MAE with ties favoring the smaller weight. Replay all available earlier detailed games for warm-up. Compare weights 0, 0.5 and 1. Keep the full chronological replay going through 2017–2021 without further fitting.

For team i returning in consecutive seasons, initialize at 0.75 times its final rating plus 0.25 times the selected weight times the arithmetic mean of other rated teams in its **previous season's conference**. Use each variant's own previous terminal ratings. Each peer has equal weight. Use zero as the center for independent teams, missing membership, or no rated peers. Use ordinary elapsed-season carry for returning teams after a gap, and zero for a first appearance. Using the old affiliation handles realignment without assuming that next season's roster or conference assignment was available. Keep the published 0.1 residual update, expanding prior-day home edge, and same-day batching. Membership is historical season metadata.

The primary set is every day 0–41 game in 2022–2025 with a prior shared ranking day for both teams from each of DOK, MAS, MOR, PGH and POM. Use the published slopes fitted separately on available 2013–2016 full-season games, and the unweighted mean of their implied margins. Compare carry, selected candidate, and composite on exactly these games. Record all early-game denominators, and use all early games as a secondary carry-versus-candidate coverage check. Do not vary the window, game sets, weights or systems after scoring. These are previously studied seasons and day-ordered retrospective forecasts. There are no historical issuance timestamps.

## Reproduce on local CPU

From the repository root at the research revision, point the scorer at the approved local Kaggle competition ZIP. It validates SHA-256 `f22cfbdebc4be247fe7182c9d7e831aed85e60f304d77a25afb7bebc53aa7fb3` before reading the archive. It reads men's detailed regular-season and NCAA tournament results, conference membership and archived ordinal series. Only counts and fitted aggregate results are emitted. The composite uses the published rank-to-margin conversion, so its error is measured in points. The ordinal archives do not supply the underlying systems' original point forecasts. [Panel protocol](../engineering/ordinal-panel-adr.md)

```sh
python3.13 -B -m unittest discover -s tests -p test_early_conference_prior.py
python3.13 -B -m benchmarks.early_conference_prior /Users/paapakusi/Projects/portfolio-publish/cbb-pregame-forecast/private-data/kaggle/march-machine-learning-mania-2026.zip
```

The zero-weight implementation must equal the product's Elo margin on every replayed game. Synthetic tests cover a realignment, independent and unrated peers, an elapsed-season gap, initialization, and same-day updates. No player inputs are required. The cited public description documents the design precedent and supplies no data to the model.

## Independent defense

Claude Sonnet 5.5 reproduced the real aggregate JSON byte for byte at `28052e7`. A separate implementation matched both Elo variants on all 120,331 replayed games and reproduced the paired interval. The review confirmed the common keys and previous-season membership rule. Interval sensitivity to the grouping of games and the limited opening-week overlap remain material. [Reviewer receipt](receipts.md)

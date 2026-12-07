# What the evidence supports

## NCAA seasons ending 2022–2025

- Margin Elo had the lowest observed MAE, RMSE, and Brier score among the four models in each league. Its MAE was **9.346 vs. 11.191** for the men’s site baseline (22,463 games) and **9.995 vs. 14.197** for the women’s site baseline (21,560 games). Adjusted efficiency scored 9.624 and 10.871 MAE on those same sets. [Tables and calibration](docs/season-results.md)
- The mean hosted training margin was **5.773 points for men** and **5.004 for women**. The fit reflects the training schedule’s matchup composition as well as venue. [Model protocol](docs/engineering/season-backtest-plan.md)
- High holdout coverage was insufficient to produce a fair men’s leaderboard. The 79-system common set was empty. The 14-system secondary cohort retained **20,699 games**, with three systems missing a pre-holdout margin fit. The frozen protocol withheld that rank. [Coverage](docs/season-results.md)

## Earlier evidence

1. The rolling rating beat the incumbent by **0.319829 points of MAE** across **795 matched historical holdouts** (11.089769 vs. 11.409598). The seven-day block interval was +0.124822 to +0.561493 points for incumbent minus rolling. This is sensitivity on 24 scored UTC days from a capped archive. The archive has no closing-line benchmark or historical publication timestamps. [Analysis](frozen_retrospective_audit.json)
2. The real manual pilot went the other way. The baseline had lower error on **2 of 3** settled games, with **8.8752** MAE against the candidate's **10.8752**. In Baylor's 90–76 win over Memphis, the −3 adjustment increased error from **4.625536** to **7.625536**. The original receipt could not explain that adjustment. [Outcome](showcase/basketball-outcome.html)
3. Issuance and settlement are different outcomes. The independently verified paired prospective checkpoint had **89 locks and zero settled** over a **2.42-day** span. The earlier predeclared cohort had **675 declared and zero scored** at its audit. Report pre-tip coverage and settlement coverage independently before asking which model is more accurate. [Engineering evidence](docs/archive/PERFORMANCE_AND_EVIDENCE.md)
4. Replaying history once instead of per game cut feature-history visits from **129,038 to 1,418** in one archived workload. An independent recheck measured warm median prepare time of **255.239 ms vs. 55.744 ms**, with identical canonical output. In a separate alternating-process run, peak RSS increased from **36,777,984 to 39,124,992 bytes**. [Benchmark evidence](docs/archive/PERFORMANCE_AND_EVIDENCE.md)
5. A model digest alone did not protect an optimized evaluator. Independent review found drift in both directions between the reference evaluator and the fast plan; the final implementation binds the exact pair before writing. The **527-assessment** archived case stayed byte-identical. [Guard and independent review](docs/archive/PERFORMANCE_AND_EVIDENCE.md)

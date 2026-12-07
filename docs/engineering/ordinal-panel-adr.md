# ADR: Coverage-qualified men’s ordinal panel

Status: accepted before computing this comparison. The primary and secondary results in the original season report remain frozen. The earlier report exposed holdout coverage and missing fits, but published no system scores. This is a separately registered comparison on the same holdout seasons.

## Decision

- Use the same approved competition ZIP, detailed results universe, game orientation, and latest shared ranking day strictly before each game day. Keep archive rows local.
- Consider every system present in the declared window. Admit every system with a usable rank pair on at least 90% of games in **each** season ending 2013–2025. Compare integer counts at the boundary. Use coverage alone for selection. POM, SAG, MOR and WLK follow the same rule. Retain the 90% floor from the original secondary comparison. Reserve the four seasons immediately before probability calibration as a recent, fixed ordinal fitting window.
- Fit ordinal margins through the origin on games ending 2013–2016 that have eligible pairs for that system. Fit logistic scales in 2017–2021. Replay the previously frozen men’s margin-Elo settings (update rate 0.1, carry 0.75) with the full earlier-day game history. Leave all fitted quantities fixed during scoring in 2022–2025.
- The panel composite is the unweighted mean of the admitted systems’ fitted margins, with its own 2017–2021 probability scale fitted on games with every panel member. It is a project benchmark built from Massey’s archived individual series.
- Score Elo, each admitted system, and the composite on a single intersection in each holdout season. Withhold the comparison if there are fewer than five admitted systems, a required training fit or calibration is unavailable, or any holdout intersection has fewer than 100 games or less than 50% of its season universe. Do not alter the rule after seeing results.
- Report the admission counts, per-season denominators, pooled MAE, RMSE and Brier with 95% season-week block intervals, and descriptive ranks by Brier. Use the registered interval method with fixed forecasts. Report paired MAE gaps against Elo with the same draws where available. Record the source digest and cohort definition.

## Why

Training coverage prevents a recent system with no historical fit from invalidating a complete panel. A single common set makes the comparison interpretable. Complete-case selection can change the mix of games, and a ranked archive date is only a day-level proxy for original availability. Any conclusion applies to the fixed overlap, with no adjustment for dependence across weeks or uncertainty in fitted parameters. An unavailable panel is a reportable outcome.

# Phase-conditional conformal defense

Claude Sonnet 5.5 reproduced the men’s and women’s aggregate outputs from `6290592` byte for byte on Python 3.13. A separate implementation reconstructed the conformal quantile, evaluated the same phases, and reproduced every gate value. Four additional bootstrap seeds also gave a failed gate in both leagues. [Original experiment and commands](phase-conformal.md) · [Review receipt](receipts.md)

The decision rule was fixed in code before the first scoring run according to the research transcript. The Git commit includes the analysis and the results, so Git alone cannot verify the timing. The conference and tournament labels describe structurally pregame game types. The archive supplies those classifications without publication timestamps. The researcher inspected schedule-structure counts before scoring and used them when combining the small postseason groups.

The paired change in worst-group shortfall was **−0.70 percentage points [−0.95, 0.00]** in men’s play and **−1.95 points [−2.17, +0.39]** in women’s play. The registered criterion required a reduction of at least one point and an interval ending below zero. The decrease in mean width was 0.042 margin points for men and 0.049 for women. The corresponding intervals for width change included zero. Men’s worst-group shortfall under the conditional model was zero in the point estimate, with a 95% interval of 0 to 0.66 percentage points.

## Exploratory diagnostics

The cross-group coverage range, draw counts, and mechanism discussion were added after scoring. Women’s postseason coverage was 90.10% on 1,434 games with 20 nonempty week blocks. It became the worst group in all 93 draws in which the conditional method increased shortfall. This is a bootstrap observation. The worst-group statistic is sensitive to resampling variation when several groups are near the target, and the single-season postseason dips have limited precision.

The reviewer also checked the first 28 archive days within the nonconference group. Conditional coverage was 89.02% over 4,592 men’s games and 88.59% over 4,443 women’s games. This cutoff was exploratory. It shows a potential timing effect within a broad game type and carries no separate confidence interval.

The men’s conference regular-season calibration RMSE rounds to 11.674 at three decimals. The original report’s 11.675 is a transcription error. The gate values and substantive verdict are unaffected.

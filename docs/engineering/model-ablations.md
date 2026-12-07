# ADR: Frozen margin-model ablations

Status: registered before running these candidates. The 2022–2025 model ladder and ordinal panel are already known. This follow-up evaluates predeclared changes on those seasons. Reserve new unseen games for confirmation before replacing a prospective forecast recipe.

## Decision

Use the approved Kaggle archive and the same 2022–2025 full matched game universes. Fit each league separately. Choose each setting by same-game prequential MAE only on seasons through 2016. Use the existing Elo rate and efficiency ridge grids as frozen baseline settings from the published report. Use 2017–2021 for any probability calibration. Give ties to the simpler variant, then use the stated grid order. Never choose a parameter using 2022–2025 scores.

- **Blend:** score efficiency weights 0, .25, .5, .75, and 1 against published margin Elo. Both inputs see only earlier-day results.
- **Margin cap:** clip the game margin used in Elo updates to ±15, ±25, or ±35 points. Compare to uncapped updates with the same rate and carry.
- **Preseason regression:** compare the existing carry grid .5, .75, and 1 against carry 1. Report the frozen baseline carry separately. Women’s existing carry of 1 gives the unchanged control.
- **Rest and travel proxy:** add an Elo margin adjustment using each team's previous strictly earlier game day and whether its two previous games were in different known archive cities. Use the difference between teams for each feature. Cap rest at seven days, with zero differential whenever either side is missing history. Use zero travel differential whenever either side lacks two unambiguous prior cities. Zero travel effect compares on those same games. Try rest weights 0, .25 and .5 points per day and travel weights 0, −.5 and −1 point for a prior city change. The archive has no coordinates or actual travel records. The indicator uses past venues and does not estimate mileage. Score rest-only, travel added, and zero-feature controls.

Report each candidate against its own control on identical holdout keys, with n, paired MAE change, a 95% season-week block interval, and availability for both schedule features. Retain a candidate for prospective validation only if its pooled holdout MAE improvement is at least 0.05 points, its paired interval excludes zero, and it improves MAE in at least three holdout seasons. Keep code out of the production path if there is no qualifying candidate.

# Scouting forecasts and evidence

Pregame Ledger records what a reader or forecaster could have known at a specified time, then adjudicates the frozen prediction against the outcome. Its performance claim is limited by the evidence actually available on identical games.

## Time and identity

Every usable input needs a canonical game and team identity, a revision, and an observed availability time. Pregame decisions require availability strictly earlier than the decision, which must itself precede tip. When only a schedule is published, the receipt says scheduled tip. A confirmed actual tip at or before a lock invalidates the pre-tip claim. A game date in an archive supports day-based ordering only. A local receipt digest links a specific payload to its provenance and does not establish when a third party saw it.

Treat schedules and finals as revisions. Keep corrections append-only and retain the scoring prefix. Missing observations, cancelled games, identity conflicts, neutral-site ambiguity and unverified final sources are explicit states with separate counts. Prevent same-day results from feeding the historical models where historical UTC availability is unknown.

## Ledger boundaries

| Generation | Purpose | Treatment |
| --- | --- | --- |
| Observations and manual forecast | Point-in-time source history and manually issued pairs | Preserve existing IDs, schema, outcomes, and correction semantics |
| Declared Dec 4–23 cohort | Frozen coverage and issuance protocol | Preserve declarations, source policy and scoring rules |
| Synthetic replay | Deterministic demonstration of locks, withheld events and adjudication | Keep fixture-only and isolated |
| Paired prospective | Same-pool incumbent and rolling forecasts | Preserve pinned recipe and official reconciliation rules |

The legacy paired cohort requires two independent registered official issuers. A future cohort can bind one official issuer before outcomes through the same forecast CLI. Each declaration owns its ledger file. Both policies use the same append-only capture and settlement schema. A conflicting correction preserves the original receipt and removes the game from active scores until a later policy explicitly defines how to resolve disputes. Older files remain separate audit evidence.

## Modeling and measurement

- The frozen incumbent adds half of the last-five margin differential to a venue edge. The rolling comparator updates ratings by a fraction of the prediction residual after each UTC day, so the opponent rating enters the update. Neither model uses possession-normalized offense, defense, or tempo.
- The paired live configuration uses a frozen +9.374464 hosted margin and zero for neutral sites. The hosted value reflects the selected history. A new fit should use only the declared training seasons and report its coverage and sample estimate.
- The capped retrospective used 795 matched holdouts, with 11.409598 incumbent MAE and 11.089769 rolling MAE. This archive has coverage and revision-time gaps. The 2-, 4- and 7-day block results describe variation on this sample. See [the aggregate](frozen_retrospective_audit.json).
- A closing spread is an evaluation comparator. For a prediction made earlier in the day, a subsequent close cannot enter the pre-tip feature set. Require a consistent margin sign, a publisher-designated close, and the same eligible game IDs for each baseline. When a game-level close lacks a quote time, label that absence and use the price for retrospective scoring only. Report ATS pushes separately. Brier and calibration require valid win probabilities. Define the probability calibration on training data.
- Fit zero-adjustment home margin, rolling team ratings and possession-based offense/defense only where the features support the respective model. Separate tuning windows from the untouched evaluation seasons. Show missingness and a coverage funnel before interpreting a metric. Beating the close is hard. Even if the rating loses, a cited pre-tip brief and useful uncertainty estimates can be valuable.

## What review caught

The first optimized cutoff evaluator could drift independently of the original model while keeping its recipe digest. Reversing the mutation exposed a second gap on new declarations. The final guard binds both implementation plan and exact recipe. Regression tests change each side and check that receipt creation is rejected. Independent verification confirmed identical archived output and zero feature replays on an idle slate. See [the performance and review archive](docs/archive/PERFORMANCE_AND_EVIDENCE.md).

An earlier settlement implementation accepted agreeing corrections as a second scored result. The fixture guard now preserves the original evidence and withholds subsequent contradictory states. Repetition with identical evidence does not create an additional scored pair. See [the decision record](NEXT_EVENT_DECISIONS.md).

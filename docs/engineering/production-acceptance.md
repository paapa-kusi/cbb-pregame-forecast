# Production acceptance

Baseline public commit `a1a9639`, measured December 7, 2026. The live site serves a static showcase. Forecast capture, scoring, and publication are separate operator steps. The legacy databases and retained receipt hashes are compatibility constraints.

## Baseline

| Measure | Release baseline `31aa19c` | Current `a1a9639` |
| --- | ---: | ---: |
| Physical product lines | 5,199 | 6,335 |
| Physical test lines | 3,096 | 3,914 |
| Radon product blocks above 10 | 43 | 43 |

Product includes root Python modules and showcase sources and builders. Tests, fixtures, generated showcase data, benchmarks, CI scripts and Markdown are outside the product count. Radon 6.0.1 covers root and showcase Python. Highest measured blocks include `cohort.declare` (44), `results_pass_audit.pilot` (38), `field.load_capture` (37), and `app.main` (34). See the [engineering brief](upgrade-brief.md) for the original counting convention and measured synthetic latency.

## Decisions and comparisons

| Component | Decision | With and without comparison |
| --- | --- | --- |
| Evidence cutoff | Keep the exclusive cutoff and visible citations. | Bundled synthetic verification covers cutoff selection and abstention. On a real documented revision, compare the earliest eligible evidence with the result of allowing a later revision into the brief. |
| Forecast models | Keep zero and site effects as baselines. Evaluate Elo and efficiency on fixed season splits. | Measure error, probability calibration, and runtime for each model on the identical archived games. Pending official archive. |
| Uncertainty | Estimate coverage using earlier training or calibration errors. Display the interval method and sample. | Measure interval coverage and width on the held-out games. Pending official archive. |
| Closing-line comparator | Keep it optional and scoring-only. | Report matched coverage and the paired error gap only where an accepted close exists. Zero verified rows at baseline. |
| Official settlement | Keep immutable locks and corrections. Await a permitted source and real coverage. | Compare identical- and conflicting-final replays with and without the correction gate. Publish real settled counts once eligible finals arrive. |
| Static publishing | Keep a tracked asset allowlist. Publish aggregates and share-safe citations. | Compare dated versus unlabelled data states, verify failed inputs produce a visible unavailable state, and collect equivalent desktop and mobile timing and accessibility checks. |

A production release needs a documented one-command path with approved inputs, a current game view with a pre-tip brief and forecast interval, and a public scoreboard that survives a missing line or delayed final. Verify from a fresh checkout and repeat hosted CI. Measure real results once the inputs and rights are available.

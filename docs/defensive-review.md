# Defensive review and repairs

All reproductions used tracked fixtures, generated values, or isolated temporary databases. The dedicated Gemini review ended at its quota before producing findings. Bounds and mutation checks below came from the independent task reviewers.

| Severity | Reproduction and outcome | Root cause | Repair |
| --- | --- | --- | --- |
| High | Adding 30 points to the third synthetic training outcome changed the first training Elo estimate from 4 to 14 | The freeze-date fitted home edge was reused at earlier validation tips | `449039a`, independent leakage probes reproduced invariance |
| High | Adding a synthetic game in an excluded season moved held-out Elo from 8.2096 to 13.43872 | Model history scanned outside the declared season set | `449039a`, independent leakage probes reproduced invariance |
| High | A spread-only fixture emitted a market Brier score and mixed providers | The evaluator interpreted its fitted spread-to-win conversion as market probability and dropped provider identity | `449039a`, independent check passed |
| High | A forecast payload (without a cutoff or synthetic label) exposed a December close even with a June scoring cutoff | Tip-time replay and reporting availability were not distinguished in the forecast API | `449039a`, independent check passed |
| Medium | Missing-all-close count was zero; null or ill-shaped odds did not consistently exit as validation errors | Comparator activation masked availability counts, and normalization iterated without validating the collection | `449039a` and `b757ffc`, sparse coverage and input regressions |
| High | Changing a later training score moved an earlier calibration forecast from 8.0 to 9.8 | Features were point-in-time, while hyperparameters had seen the full training block | `ca050d8`, tuning ends before the calibration block starts |
| Medium | December odds changed a report with a June as-of date | Quote coverage applied the tip boundary without also applying the report boundary | `ca050d8`, qualify availability strictly before both clocks |
| Low | A null issuer passed policy declaration validation | The identifier check coerced the input to text | `ca050d8`, reject non-string issuers before creating a ledger |
| Medium | Missing-snapshot page flagged by axe at all three sizes | Generic comparison container had an accessible name without a suitable role | `8b74dc6`, 3 to 0 violations across the 27 running scans |
| Low | Synthetic producer SIGTERM returned 241 through the wrapper instead of 143 | A negative subprocess return code escaped into the CLI exit | `47a3e35`, red regression first |
| Low | Python 3.13 emitted 28 unclosed connections during the baseline suite | SQLite's transaction context does not close the connection | `26b85ef`, `290ad8a`; no warnings in the 103-test integration after cleanup of new policy fixtures in `9feafca` |

Evaluator review also measured a scale limit: synthetic fit took 0.034, 0.098, and 0.352 seconds for 16, 32, and 64 train games. Each query replays its historical prefix, and the efficiency model repeatedly walks box scores. These measurements do not establish full-season throughput. Two consecutive finding-free adversarial passes are outstanding.

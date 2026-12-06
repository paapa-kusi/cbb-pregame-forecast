# Synthetic market evaluator smoke result

Seed 2024, 50 training games and 36 matched evaluation games. Every margin metric uses the same game IDs. ATS uses decided bets; pushes and cases with no predicted edge are excluded from that denominator. These generated outcomes verify implementation only.

| Output | Margin n | MAE | RMSE | ATS wins / decided (95% Wilson) | Brier |
| --- | ---: | ---: | ---: | --- | ---: |
| zero | 36 | 10.6667 | 12.6447 | 16/34 (31.5%–63.3%) | 0.2500 |
| site_edge | 36 | 9.7969 | 11.9300 | 17/35 (33.0%–64.4%) | 0.2361 |
| incumbent | 36 | 7.0583 | 9.2784 | 21/34 (45.0%–76.1%) | 0.1672 |
| elo | 36 | 7.8306 | 9.7395 | 19/35 (38.2%–69.5%) | 0.1681 |
| efficiency | 36 | 6.8231 | 9.1432 | 21/35 (43.6%–74.4%) | 0.1652 |
| market | 36 | 7.2361 | 9.0427 | Unavailable | Unavailable |

The fixture line has no moneyline and is the ATS reference. The intervals assume independent games. No real market performance or betting result is inferred.

Reproduce with `PYTHONPATH=tests python3 -B -m unittest test_market_eval.GoldenTest`.

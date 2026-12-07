# NCAA Division I retrospective season results

Held-out seasons ending 2022–2025. Each league uses its own model parameters and common game set. Tune through 2016, calibrate on 2017–2021, and walk forward by archive game day. Earlier-day holdout results update ratings under the same frozen parameters. The archive dates are a proxy for when results and rankings became available. The site-only baseline is the mean hosted margin in each league’s training games, which also reflects matchup composition. [Frozen protocol](engineering/season-backtest-plan.md)

Margin errors are in points. Brackets show descriptive 95% intervals from 2,000 seeded seven-day-block samples within seasons. Counts are observed. The procedure keeps forecasts fixed and does not capture dependence across weeks. Calibration measures the win probability for the lower-ID team. Empty bins are omitted, and intervals require enough blocks and both outcomes for each bin.

![Reliability plots showing mean predicted probability and observed win rate for margin Elo and adjusted efficiency in each league. Numeric bins and intervals follow.](images/season-calibration.png)

## Men’s Division I

Fitted site baseline **5.773 points** at home. Margin Elo update rate 0.1, carry 0.75, efficiency ridge 5.0.
Tuning 72,155 games (2003–2016). Calibration 25,713 games (2017–2021).
The holdouts include 22,195 regular-season and 268 NCAA tournament games.

| Model | Games | MAE | RMSE | Brier | Winner accuracy | Log loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Zero margin | 22,463 | 11.951 [11.566, 12.325] | 15.134 [14.602, 15.643] | 0.2500 [0.2500, 0.2500] | 50.0% | 0.6931 |
| Fitted home edge | 22,463 | 11.191 [10.966, 11.406] | 14.287 [13.982, 14.581] | 0.2314 [0.2271, 0.2357] | 62.8% | 0.6555 |
| Margin Elo | 22,463 | 9.346 [9.230, 9.453] | 11.816 [11.660, 11.968] | 0.1848 [0.1799, 0.1895] | 71.5% | 0.5453 |
| Adjusted efficiency | 22,463 | 9.624 [9.400, 9.868] | 12.262 [11.919, 12.630] | 0.1910 [0.1870, 0.1948] | 70.5% | 0.5614 |

| Season ending | Games | Elo MAE | Adjusted efficiency MAE | Adjusted efficiency Brier |
| --- | ---: | ---: | ---: | ---: |
| 2022 | 5,412 | 9.240 [9.007, 9.468] | 9.510 [9.110, 10.016] | 0.1913 [0.1828, 0.1988] |
| 2023 | 5,669 | 9.290 [9.111, 9.491] | 9.521 [9.179, 9.993] | 0.1926 [0.1850, 0.1995] |
| 2024 | 5,674 | 9.428 [9.257, 9.604] | 9.720 [9.376, 10.219] | 0.1916 [0.1838, 0.1977] |
| 2025 | 5,708 | 9.422 [9.163, 9.695] | 9.739 [9.275, 10.331] | 0.1883 [0.1790, 0.1965] |

### Men’s calibration

| Model | Forecast bin | Games | Mean forecast | Observed win rate | 95% CI |
| --- | --- | ---: | ---: | ---: | ---: |
| Zero margin | 40%–60% | 22,463 | 50.0% | 49.3% | 48.6%–49.9% |
| Fitted home edge | 20%–40% | 9,848 | 36.0% | 34.5% | 32.4%–36.3% |
| Fitted home edge | 40%–60% | 2,763 | 50.0% | 51.1% | 49.7%–52.8% |
| Fitted home edge | 60%–80% | 9,852 | 64.0% | 63.6% | 61.6%–65.6% |
| Margin Elo | 0%–20% | 3,526 | 12.2% | 11.5% | 10.4%–12.8% |
| Margin Elo | 20%–40% | 5,209 | 30.1% | 30.7% | 29.4%–31.9% |
| Margin Elo | 40%–60% | 5,306 | 50.0% | 49.3% | 47.9%–50.7% |
| Margin Elo | 60%–80% | 5,126 | 70.0% | 68.2% | 66.9%–69.4% |
| Margin Elo | 80%–100% | 3,296 | 87.8% | 89.5% | 88.0%–90.9% |
| Adjusted efficiency | 0%–20% | 3,192 | 13.0% | 12.2% | 11.0%–13.5% |
| Adjusted efficiency | 20%–40% | 5,548 | 30.0% | 31.2% | 29.4%–33.0% |
| Adjusted efficiency | 40%–60% | 5,094 | 50.0% | 48.9% | 47.5%–50.3% |
| Adjusted efficiency | 60%–80% | 5,525 | 70.1% | 67.6% | 65.9%–69.2% |
| Adjusted efficiency | 80%–100% | 3,104 | 87.1% | 87.6% | 86.1%–89.1% |

## Women’s Division I

Fitted site baseline **5.004 points** at home. Margin Elo update rate 0.1, carry 1.0, efficiency ridge 5.0.
Tuning 36,471 games (2010–2016). Calibration 24,638 games (2017–2021).
The holdouts include 21,292 regular-season and 268 NCAA tournament games.

| Model | Games | MAE | RMSE | Brier | Winner accuracy | Log loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Zero margin | 21,560 | 14.821 [14.283, 15.397] | 18.794 [17.999, 19.626] | 0.2500 [0.2500, 0.2500] | 50.0% | 0.6931 |
| Fitted home edge | 21,560 | 14.197 [13.772, 14.645] | 18.160 [17.540, 18.789] | 0.2399 [0.2370, 0.2425] | 59.6% | 0.6727 |
| Margin Elo | 21,560 | 9.995 [9.820, 10.179] | 12.637 [12.402, 12.893] | 0.1595 [0.1553, 0.1634] | 75.8% | 0.4792 |
| Adjusted efficiency | 21,560 | 10.871 [10.403, 11.400] | 14.066 [13.323, 14.873] | 0.1709 [0.1679, 0.1737] | 74.2% | 0.5111 |

| Season ending | Games | Elo MAE | Adjusted efficiency MAE | Adjusted efficiency Brier |
| --- | ---: | ---: | ---: | ---: |
| 2022 | 5,127 | 9.911 [9.593, 10.319] | 10.709 [9.917, 11.847] | 0.1754 [0.1705, 0.1807] |
| 2023 | 5,441 | 10.040 [9.688, 10.443] | 10.810 [9.942, 12.002] | 0.1723 [0.1651, 0.1784] |
| 2024 | 5,481 | 10.061 [9.771, 10.383] | 11.026 [10.202, 12.089] | 0.1719 [0.1665, 0.1766] |
| 2025 | 5,511 | 9.963 [9.635, 10.337] | 10.929 [10.031, 12.042] | 0.1644 [0.1576, 0.1706] |

### Women’s calibration

| Model | Forecast bin | Games | Mean forecast | Observed win rate | 95% CI |
| --- | --- | ---: | ---: | ---: | ---: |
| Zero margin | 40%–60% | 21,560 | 50.0% | 50.9% | 50.2%–51.7% |
| Fitted home edge | 20%–40% | 9,843 | 39.7% | 40.5% | 38.5%–42.3% |
| Fitted home edge | 40%–60% | 2,016 | 50.0% | 50.4% | 48.1%–52.5% |
| Fitted home edge | 60%–80% | 9,701 | 60.3% | 61.7% | 60.2%–63.1% |
| Margin Elo | 0%–20% | 4,576 | 9.5% | 9.3% | 8.4%–10.2% |
| Margin Elo | 20%–40% | 4,006 | 29.8% | 31.0% | 29.6%–32.4% |
| Margin Elo | 40%–60% | 3,926 | 50.0% | 50.5% | 48.8%–52.1% |
| Margin Elo | 60%–80% | 4,127 | 70.1% | 69.4% | 68.0%–70.7% |
| Margin Elo | 80%–100% | 4,925 | 90.3% | 90.8% | 89.9%–91.6% |
| Adjusted efficiency | 0%–20% | 3,645 | 11.3% | 9.6% | 8.6%–10.5% |
| Adjusted efficiency | 20%–40% | 4,727 | 30.2% | 29.7% | 28.3%–31.1% |
| Adjusted efficiency | 40%–60% | 4,443 | 50.2% | 50.8% | 49.2%–52.3% |
| Adjusted efficiency | 60%–80% | 4,800 | 69.8% | 71.0% | 69.4%–72.5% |
| Adjusted efficiency | 80%–100% | 3,945 | 88.7% | 90.4% | 89.5%–91.4% |


## Men’s ordinal coverage

### All systems

Common games by season (matched/eligible) 2022 0/5,412, 2023 0/5,669, 2024 0/5,674, 2025 0/5,708. Of the 79 systems with holdout rows, 29 had no margin fit. The common set had zero games in every season, so the protocol withheld the leaderboard.

### High-coverage systems

Common games by season (matched/eligible) 2022 4,960/5,412, 2023 5,223/5,669, 2024 5,242/5,674, 2025 5,274/5,708. Fourteen systems passed the coverage floor on 20,699 common games. Three lacked a training margin fit (EMK, INC, JNG), so the frozen protocol withheld their joint leaderboard.

<details>
<summary>Men’s prior-day ordinal coverage by system</summary>

| System | 2022 | 2023 | 2024 | 2025 | Secondary coverage floor | Pre-holdout fit |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| 7OT | 3,753 | 2,542 | 4,269 | 4,331 | Below floor | Available |
| AP | 182 | 256 | 222 | 264 | Below floor | Available |
| ARG | 3,771 | 4,192 | 4,269 | 4,331 | Below floor | Available |
| ATP | 1,967 | 4,822 | 0 | 0 | Below floor | Unavailable |
| BAR | 2,314 | 4,477 | 4,269 | 2,513 | Below floor | Unavailable |
| BBT | 4,568 | 4,822 | 4,858 | 5,274 | Below floor | Available |
| BIH | 4,568 | 4,477 | 4,553 | 4,611 | Below floor | Available |
| BMN | 0 | 0 | 3,453 | 3,868 | Below floor | Unavailable |
| BNZ | 2,314 | 5,223 | 5,242 | 4,996 | Below floor | Unavailable |
| BWE | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| CBR | 4,265 | 4,477 | 0 | 0 | Below floor | Unavailable |
| COL | 3,528 | 4,192 | 4,269 | 4,331 | Below floor | Available |
| CWL | 4,568 | 0 | 0 | 0 | Below floor | Unavailable |
| DAV | 4,566 | 4,192 | 0 | 0 | Below floor | Available |
| DCI | 3,990 | 4,192 | 4,269 | 4,996 | Below floor | Available |
| DES | 211 | 209 | 222 | 267 | Below floor | Available |
| DII | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| DOK | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| DOL | 4,568 | 5,223 | 4,553 | 3,868 | Below floor | Available |
| DP | 0 | 0 | 4,553 | 3,868 | Below floor | Unavailable |
| DUN | 4,568 | 5,213 | 5,232 | 5,270 | Below floor | Available |
| EBP | 4,960 | 5,210 | 4,122 | 5,274 | Below floor | Available |
| EMK | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Unavailable |
| ESR | 2,684 | 163 | 3,119 | 4,106 | Below floor | Unavailable |
| FAS | 4,568 | 4,477 | 4,553 | 4,331 | Below floor | Available |
| HAS | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| INC | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Unavailable |
| JJK | 1,967 | 3,681 | 3,840 | 3,859 | Below floor | Unavailable |
| JNG | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Unavailable |
| KCX | 2,314 | 1,160 | 0 | 0 | Below floor | Unavailable |
| KLK | 0 | 4,477 | 0 | 0 | Below floor | Available |
| KPI | 0 | 0 | 183 | 804 | Below floor | Available |
| KPK | 4,568 | 5,223 | 5,242 | 5,274 | Below floor | Available |
| KRA | 1,967 | 1,856 | 0 | 0 | Below floor | Available |
| LAB | 1,967 | 0 | 0 | 2,847 | Below floor | Unavailable |
| LAW | 2,684 | 67 | 67 | 0 | Below floor | Unavailable |
| LMC | 492 | 473 | 1,491 | 180 | Below floor | Available |
| LOG | 3,771 | 3,964 | 4,070 | 2,847 | Below floor | Available |
| MAS | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| MB | 0 | 4,192 | 4,269 | 4,331 | Below floor | Available |
| MGS | 0 | 0 | 4,858 | 3,868 | Below floor | Unavailable |
| MMG | 1,214 | 2,882 | 2,805 | 3,185 | Below floor | Unavailable |
| MOR | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| NET | 3,771 | 4,192 | 4,269 | 4,331 | Below floor | Unavailable |
| NOL | 3,478 | 4,192 | 4,070 | 4,331 | Below floor | Available |
| OMN | 2,314 | 1,160 | 183 | 0 | Below floor | Unavailable |
| OMY | 0 | 0 | 4,070 | 2,847 | Below floor | Available |
| PAC | 0 | 0 | 5,242 | 5,274 | Below floor | Unavailable |
| PGH | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| PIR | 3,478 | 3,587 | 3,702 | 3,528 | Below floor | Unavailable |
| POM | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| REW | 492 | 1,503 | 1,800 | 1,144 | Below floor | Available |
| RME | 0 | 4,192 | 0 | 0 | Below floor | Unavailable |
| RMS | 0 | 4,822 | 4,858 | 4,996 | Below floor | Unavailable |
| RPI | 0 | 67 | 2,149 | 4,331 | Below floor | Available |
| RT | 4,568 | 4,477 | 4,553 | 3,849 | Below floor | Available |
| RTH | 3,299 | 3,964 | 3,453 | 3,868 | Below floor | Available |
| RTP | 3,990 | 4,822 | 4,858 | 0 | Below floor | Available |
| RWP | 67 | 1,503 | 0 | 0 | Below floor | Unavailable |
| SAG | 4,960 | 5,223 | 0 | 0 | Below floor | Available |
| SEL | 3,528 | 2,882 | 2,805 | 0 | Below floor | Available |
| SFX | 4,960 | 5,223 | 5,242 | 0 | Below floor | Available |
| SMS | 4,960 | 5,223 | 4,858 | 5,274 | Below floor | Unavailable |
| SP | 67 | 0 | 0 | 0 | Below floor | Available |
| SPR | 3,770 | 5,223 | 4,553 | 4,611 | Below floor | Available |
| SPW | 67 | 0 | 0 | 0 | Below floor | Available |
| SRS | 67 | 3,964 | 4,070 | 3,868 | Below floor | Unavailable |
| STH | 3,771 | 2,542 | 4,070 | 0 | Below floor | Available |
| STY | 0 | 1,856 | 5,242 | 4,996 | Below floor | Unavailable |
| TPR | 3,299 | 4,192 | 3,702 | 0 | Below floor | Available |
| TRK | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| TRP | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| USA | 189 | 250 | 224 | 268 | Below floor | Available |
| WAB | 0 | 0 | 0 | 469 | Below floor | Unavailable |
| WIL | 4,960 | 5,223 | 5,242 | 5,274 | Pass | Available |
| WLK | 3,990 | 4,192 | 4,269 | 4,106 | Below floor | Available |
| WMV | 1,967 | 1,856 | 0 | 0 | Below floor | Unavailable |
| WOB | 1,967 | 1,856 | 0 | 0 | Below floor | Available |
| WOL | 3,299 | 3,964 | 3,453 | 3,868 | Below floor | Available |

</details>

## Source and coverage limits

The competition supplies no women’s Massey ordinals. Neither league has a verified closing-line match, so market MAE, ATS and market calibration are unavailable. This backtest measures archived games. The archived prospective checkpoint uses a separate ledger.

Source ZIP SHA-256 f22cfbdebc4be247fe7182c9d7e831aed85e60f304d77a25afb7bebc53aa7fb3. Keep the archive local under its [competition rules](https://www.kaggle.com/competitions/march-machine-learning-mania-2026/rules).

Frozen men's run wall time 749.17 seconds (Python 3.13.5, a1a9639). Women's run with intervals 384.66 seconds (Python 3.13.5, code matching 1a95a57). The runs overlapped and used different league sizes. The men’s interval replay took 289.26 seconds with the frozen fit and reproduced every aggregate point estimate.

Reproduce from a clean clone with the locally downloaded approved archive.

```sh
python3.13 -B ncaa_backtest.py private-data/kaggle/march-machine-learning-mania-2026.zip --league M --intervals
python3.13 -B ncaa_backtest.py private-data/kaggle/march-machine-learning-mania-2026.zip --league W --intervals
```

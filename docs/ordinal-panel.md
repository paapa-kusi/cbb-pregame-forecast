# Men’s public ordinal panel

The [registered coverage rule](engineering/ordinal-panel-adr.md) admitted DOK, MAS, MOR, PGH, and POM. SAG and WLK missed the per-season floor. The original withheld leaderboards remain in the [season report](season-results.md).

The same 20,699 games appear in every row, with 4,960 in 2022, 5,223 in 2023, 5,242 in 2024, and 5,274 in 2025. Each system contributes a margin inferred from its archived pregame rank gap. The panel composite averages those five margins. All probability scales use the common 2017–2021 calibration games.

Brackets show descriptive 95% season-week block intervals. Positive paired gaps favor Elo. The DOK and POM intervals include zero. The intervals are unadjusted for multiple comparisons.

| Brier rank | Comparator | Games | MAE | RMSE | Brier | MAE minus Elo |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Margin Elo | 20,699 | 9.267 [9.172, 9.368] | 11.697 [11.566, 11.827] | 0.1890 [0.1853, 0.1928] | — |
| 2 | DOK | 20,699 | 9.337 [9.219, 9.462] | 11.841 [11.675, 12.008] | 0.1949 [0.1912, 0.1984] | 0.070 [-0.028, 0.165] |
| 3 | POM | 20,699 | 9.351 [9.244, 9.460] | 11.845 [11.691, 12.004] | 0.1949 [0.1912, 0.1986] | 0.084 [-0.007, 0.174] |
| 4 | Panel composite | 20,699 | 9.365 [9.249, 9.484] | 11.878 [11.717, 12.044] | 0.1955 [0.1915, 0.1993] | 0.097 [0.001, 0.192] |
| 5 | MAS | 20,699 | 9.491 [9.362, 9.625] | 12.049 [11.869, 12.237] | 0.1983 [0.1946, 0.2020] | 0.223 [0.113, 0.326] |
| 6 | MOR | 20,699 | 9.635 [9.506, 9.765] | 12.195 [12.022, 12.373] | 0.2004 [0.1970, 0.2037] | 0.367 [0.267, 0.464] |
| 7 | PGH | 20,699 | 9.721 [9.575, 9.870] | 12.337 [12.140, 12.531] | 0.2036 [0.1998, 0.2074] | 0.454 [0.323, 0.579] |

## Reproduce

Use the approved local ZIP. The scorer emits per-system season coverage and aggregate metrics.

ZIP SHA-256 `f22cfbdebc4be247fe7182c9d7e831aed85e60f304d77a25afb7bebc53aa7fb3`.

```sh
python3.13 -B ncaa_backtest.py private-data/kaggle/march-machine-learning-mania-2026.zip --ordinal-panel
```

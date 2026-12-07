# Season-holdout ablations

Settings were selected using training seasons through 2016. Each paired comparison uses the same eligible games in seasons ending 2022–2025. Negative changes favor the variant. Brackets are descriptive 95% season-week block intervals. These seasons were already used in the model ladder. [Registered protocol](engineering/model-ablations.md)

Only the women’s blend met the retention rule. It remains a candidate for validation on unseen games. The production path retains the published Elo settings. The no-cap control won training in both leagues. Men’s carry was already part of the baseline.

## Men’s Division I

| Ablation | Selected setting | Games | Control MAE | Variant MAE | Paired change |
| --- | --- | ---: | ---: | ---: | ---: |
| Elo and efficiency blend | 0.25 | 22,463 | 9.346 | 9.333 | -0.013 [-0.034, +0.010] |
| Margin cap | Uncapped | 22,463 | 9.346 | 9.346 | +0.000 [+0.000, +0.000] |
| Preseason carry | 0.75 | 22,463 | 9.386 | 9.346 | -0.039 [-0.061, -0.017] |
| Rest only | 0 | 22,463 | 9.346 | 9.346 | +0.000 [+0.000, +0.000] |
| Prior-city change added | -1 | 22,463 | 9.346 | 9.317 | -0.030 [-0.039, -0.020] |
| Rest and prior-city change | Rest 0, city change -1 | 22,463 | 9.346 | 9.317 | -0.030 [-0.039, -0.020] |

Rest was available for 21,594 of 22,463 games, and previous venue changes for 20,797. The archive provides venue identities. It cannot verify actual travel.

## Women’s Division I

| Ablation | Selected setting | Games | Control MAE | Variant MAE | Paired change |
| --- | --- | ---: | ---: | ---: | ---: |
| Elo and efficiency blend | 0.25 | 21,560 | 9.995 | 9.935 | -0.060 [-0.089, -0.029] |
| Margin cap | Uncapped | 21,560 | 9.995 | 9.995 | +0.000 [+0.000, +0.000] |
| Preseason carry | 1 | 21,560 | 9.995 | 9.995 | +0.000 [+0.000, +0.000] |
| Rest only | 0 | 21,560 | 9.995 | 9.995 | +0.000 [+0.000, +0.000] |
| Prior-city change added | -1 | 21,560 | 9.995 | 9.973 | -0.022 [-0.030, -0.013] |
| Rest and prior-city change | Rest 0, city change -1 | 21,560 | 9.995 | 9.973 | -0.022 [-0.030, -0.013] |

Rest was available for 20,683 of 21,560 games, and previous venue changes for 19,895. The archive provides venue identities. It cannot verify actual travel.

## Reproduce

Run both leagues against the approved local ZIP. The script emits aggregates only.

```sh
python3.13 -B benchmarks/ncaa_ablations.py private-data/kaggle/march-machine-learning-mania-2026.zip --league M
python3.13 -B benchmarks/ncaa_ablations.py private-data/kaggle/march-machine-learning-mania-2026.zip --league W
```

# Women’s Elo decomposition correction

Independent Codex review reproduced the original 23,505-byte aggregate and independently rebuilt the primary decomposition and paired intervals. It found that one sensitivity averaged signed Elo and efficiency gaps before taking the absolute value. Opposing favorites could cancel. The registered formula takes the mean of the two absolute gaps. Venue remains oriented to Elo’s favorite.

The corrected replay changed only that sensitivity. The composition share moved from 34.3% [27.3%, 41.9%] to **36.4% [29.1%, 43.8%]**. The primary share is **57.1% [46.1%, 66.4%]**, and the registered verdict remains inconclusive. Intervals below are rounded directly from the corrected JSON.

| Strata | Men’s games | Women’s games | Gap in Elo advantage | Composition | Within type | Composition share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Elo sextiles by venue | 22,463 | 21,560 | 0.599 [0.404, 0.816] | 0.342 [0.204, 0.501] | 0.257 [0.170, 0.348] | 0.571 [0.461, 0.664] |
| Elo sextiles pooled over venue | 22,463 | 21,560 | 0.599 [0.404, 0.816] | 0.345 [0.191, 0.522] | 0.254 [0.174, 0.338] | 0.576 [0.440, 0.685] |
| Mean absolute gaps by Elo-oriented venue | 22,463 | 21,560 | 0.599 [0.404, 0.816] | 0.218 [0.129, 0.326] | 0.381 [0.257, 0.513] | 0.364 [0.291, 0.438] |
| Elo deciles by venue | 22,399 | 21,247 | 0.586 [0.391, 0.805] | 0.399 [0.232, 0.592] | 0.188 [0.113, 0.267] | 0.680 [0.544, 0.797] |

On the games retained by the decile analysis, the independent review obtained 57.0% for sextiles and 68.0% for deciles. The partition still affects the estimate when the denominator is held fixed.

Git records the registration and code commit before the results commit. It establishes commit order. The 2022–2025 games had already been evaluated in earlier project work, and archive day is an approximation for information availability. The paired intervals hold forecasts fixed and resample weeks within seasons.

Run the original report’s command at correction commit `855b5b9` to reproduce the corrected aggregate. The complete local CPU replay took 400.38 seconds. Corrected output SHA-256 `87c2ab409fa4a704061cc3452dce9cb83fb1ffe3eccb08d36954f7054e1352b2`.

[Original report and registration](womens-elo-gap.md) · [Original aggregate](womens-elo-gap.json) · [Corrected aggregate](womens-elo-gap-corrected.json) · [Review receipt](receipts.md)

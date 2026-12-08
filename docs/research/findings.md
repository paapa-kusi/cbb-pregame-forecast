# Research round findings

Elo’s larger MAE advantage over adjusted efficiency in women’s basketball was concentrated in games with an absolute pregame Elo rating gap of at least 13.31 points, a cutoff fixed from training games. Across 44,023 men’s and women’s holdout games, this group contributed 0.615 points to the 0.599-point women-minus-men advantage. The other five groups offset 0.016 points. In the high-gap group, Elo’s advantage over efficiency was 2.419 points in 6,704 women’s games and 1.216 points in 2,530 men’s games. The decomposition cannot determine whether the main explanation is how often each league plays these games or how the models perform within them. Its result changes with the matchup definition. [Study](womens-elo-gap.md) · [Correction and independent defense](womens-elo-gap-correction.md)

**Résumé bullet**

- Identified where Elo’s forecasting advantage concentrates across 44,023 NCAA holdout games by replaying frozen forecasts and grouping games by pregame Elo rating gap. In the highest-gap group, Elo reduced MAE versus adjusted efficiency by 2.42 points in women’s games and 1.22 in men’s games.

**README recommendation.** Keep the existing headline and present the mismatch result as a research finding. It describes where the observed advantage occurs on previously studied seasons. The estimated split between matchup frequency and within-group performance depends on the grouping.

## Other results

- **Phase-conditional conformal intervals.** Women’s worst-group coverage shortfall fell by 1.95 percentage points on 21,560 games, with a paired 95% interval of −2.17 to +0.39 points for the change. Men’s shortfall fell by 0.70 points on 22,463 games. Both missed the fixed success gate. In the exploratory bootstrap diagnostic, postseason was the worst group in all 93 women’s draws where conditioning increased the shortfall. [Study](phase-conformal.md) · [Independent defense](phase-conformal-defense.md)
- **Preseason conference prior.** On 4,900 common men’s games in archive days 10–41, the panel scored 9.700 MAE and existing Elo carry scored 9.487. Conference centering scored 9.448, a paired gain of 0.039 points over carry. The 95% interval for the change was −0.0775 to +0.0009, and omitting 2025 reduced the gain to 0.019 points. [Study and independent defense](early-conference-prior.md)

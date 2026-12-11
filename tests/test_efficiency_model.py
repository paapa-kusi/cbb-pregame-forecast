"""Generated seasons check that efficiency_model cannot see the future and is deterministic."""

import random
import unittest

try:
    import numpy as np
    from efficiency_model import GameTable, fit_predict, load_params, walk_forward
except ImportError:  # numpy is not in the CI requirements yet
    np = None


def _season_games(seed=7, teams=24, seasons=(2020, 2021, 2022), days=range(3, 70, 2)):
    rng = random.Random(seed)
    strength = {t: rng.gauss(0, 8) for t in range(1, teams + 1)}
    games = []
    for season in seasons:
        for day in days:
            order = rng.sample(sorted(strength), 10)
            for home, away in zip(order[::2], order[1::2]):
                neutral = rng.random() < 0.2
                edge = strength[home] - strength[away] + (0 if neutral else 3.5)
                base = rng.randint(55, 80)
                margin = round(edge + rng.gauss(0, 10)) or 1
                games.append({"season": season, "day": day, "home": home, "away": away, "neutral": neutral,
                              "home_score": base + max(margin, 0), "away_score": base + max(-margin, 0)})
    return games


@unittest.skipIf(np is None, "numpy not installed")
class EfficiencyModelTests(unittest.TestCase):
    def setUp(self):
        shipped = load_params("M")
        # Every optional feature on, so each code path is covered.
        self.variants = [shipped, dict(shipped, rest=True, tau=120.0, tempo_alpha=0.5, lam_team_home=50.0)]
        self.games = _season_games()

    def test_forecasts_ignore_every_later_game(self):
        full = GameTable.from_dicts(self.games)
        cut = (2021, 41)
        keep = [g for g in self.games if (g["season"], g["day"]) <= cut]
        short = GameTable.from_dicts(keep)
        for params in self.variants:
            target_full = full.season <= 2022
            got = walk_forward(full, target_full, params)
            ref = walk_forward(short, short.season <= 2022, params)
            n = len(short)
            for a, b in zip(got, ref):
                np.testing.assert_array_equal(a[:n], b)  # bit-identical, not approximately equal
            later = [g for g in self.games if (g["season"], g["day"]) > cut]
            with self.assertRaises(ValueError):
                fit_predict(self.games, [dict(later[0], neutral=False)], params)

    def test_fit_predict_is_deterministic_and_order_free(self):
        history = [g for g in self.games if g["season"] < 2022 or g["day"] < 31]
        targets = [{"season": 2022, "day": 31, "home": 1, "away": 2, "neutral": False},
                   {"season": 2022, "day": 31, "home": 3, "away": 99, "neutral": True}]  # 99 is unseen
        shuffled = history[:]
        random.Random(1).shuffle(shuffled)
        for params in self.variants:
            first = fit_predict(history, targets, params)
            self.assertEqual(first, fit_predict(history, targets, params))
            self.assertEqual(first, fit_predict(shuffled, targets, params))
            self.assertTrue(all(0 < f.win_prob_home < 1 and f.total > 0 for f in first))


if __name__ == "__main__":
    unittest.main()

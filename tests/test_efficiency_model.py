"""Generated seasons check that efficiency_model cannot see the future and is deterministic."""

import random
import unittest

try:
    import numpy as np
    from efficiency_model import GameTable, fit_predict, load_params, schedule_clusters, walk_forward
except ImportError:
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


# BLAS rounding varies between identical calls (about 1e-12 with Accelerate), so equality is to this
# tolerance. Any dependence on a later game moves a forecast by far more.
NOISE = 1e-8


def _values(forecasts):
    return [(f.margin, f.total, f.win_prob_home) for f in forecasts]


@unittest.skipIf(np is None, "numpy not installed")
class EfficiencyModelTests(unittest.TestCase):
    def setUp(self):
        shipped = load_params("M")
        # Every optional feature on, so each code path is covered.
        self.variants = [shipped, dict(shipped, rest=True, tau=120.0, tempo_alpha=0.5, lam_team_home=50.0),
                         dict(shipped, tau=100.0, prior_decay_tau=200.0, conf_carry=0.2,
                              median_map=[0.95, 0.8, -0.2, 0.2, -0.2, 0.3, 0.05, 0.03])]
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
                np.testing.assert_allclose(a[:n], b, rtol=0, atol=NOISE)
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
            for again in (history, shuffled):
                np.testing.assert_allclose(_values(fit_predict(again, targets, params)), _values(first),
                                           rtol=0, atol=NOISE)
            self.assertTrue(all(0 < f.win_prob_home < 1 and f.total > 0 for f in first))

    def test_schedule_clusters_recover_conferences_and_drop_one_off_series(self):
        games = []
        conferences = [list(range(1, 7)), list(range(11, 17))]
        day = 1
        for conf in conferences:
            for i, x in enumerate(conf):
                for y in conf[i + 1:]:
                    for home, away in ((x, y), (y, x)):
                        games.append({"season": 2020, "day": day, "home": home, "away": away,
                                      "neutral": False, "home_score": 70, "away_score": 60})
                        day += 1
        # A non-conference home-and-home between conferences, and a neutral-site rematch.
        games += [{"season": 2020, "day": day + k, "home": h, "away": a, "neutral": n,
                   "home_score": 70, "away_score": 65}
                  for k, (h, a, n) in enumerate(((1, 11, False), (11, 1, False), (2, 12, True)))]
        games.append({"season": 2020, "day": day + 5, "home": 99, "away": 1, "neutral": False,
                      "home_score": 50, "away_score": 80})
        clusters = schedule_clusters(GameTable.from_dicts(games), 2020)
        self.assertEqual(sorted(clusters), conferences[0] + conferences[1])
        self.assertEqual(len({clusters[x] for x in conferences[0]}), 1)
        self.assertEqual(len({clusters[x] for x in conferences[1]}), 1)
        self.assertNotEqual(clusters[1], clusters[11])


if __name__ == "__main__":
    unittest.main()

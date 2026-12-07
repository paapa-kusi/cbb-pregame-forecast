from dataclasses import replace
from types import SimpleNamespace
import unittest

from benchmarks.ncaa_ablations import _Comparison, _capped, _choose, run_ablation
from ncaa_scorecard import HOLDOUT_SEASONS
from ncaa_walkforward import Game, _days, _elo_margins


def game(year, day, margin=20, opponent=2):
    return Game(year, day, 1, opponent, 0, 50 + margin, 50, 70, 70)


class AblationsTests(unittest.TestCase):
    def test_cap_clips_the_update_only_and_waits_for_the_next_day(self):
        games = [game(2016, 1, 50), game(2016, 1, 0, 3), game(2016, 2, 0)]
        days = _days(games)
        baseline = list(_elo_margins(days, .1, 1))
        self.assertEqual(baseline, [0, 0, 10])
        self.assertEqual(list(_elo_margins(_capped(days, 999), .1, 1)), baseline)
        self.assertEqual(list(_elo_margins(_capped(days, 15), .1, 1)), [0, 0, 3])

    def test_training_ties_keep_control_and_never_see_holdout_errors(self):
        self.assertEqual(_choose([(0, 7)], [(0, [7, 999]), (1, [7, 0])])[:2], (0, [7, 999]))
        games = [game(year, day) for year in (2016, 2017, *HOLDOUT_SEASONS) for day in (1, 8)]
        features = dict.fromkeys((g.key for g in games), SimpleNamespace(
            rest=2, travel=1, rest_available=True, travel_available=False))
        for league in ("M", "W"):
            with self.subTest(league=league):
                before = run_ablation(games, league, features)
                changed = [replace(g, score_a=g.score_a + 500) if g.season >= 2022 else g for g in games]
                after = run_ablation(changed, league, features)
                for key, metric in before.items():
                    if not isinstance(metric, dict) or "training_grid" not in metric:
                        continue
                    self.assertEqual(metric["training_grid"], after[key]["training_grid"])
                    self.assertEqual(metric["setting"], after[key]["setting"])
                    self.assertEqual(metric["n"], 8)
                self.assertEqual(before["availability"][2022], {"n": 2, "rest": 2, "travel": 0})
                if league == "W":
                    self.assertEqual(before["published_carry_vs_no_shrinkage"]["mae_change"], 0)

    def test_paired_interval_weights_games_and_leaves_calibration_out(self):
        games = [game(2016, 1), game(2017, 1)]
        for year in HOLDOUT_SEASONS:
            games.extend((game(year, 1), game(year, 1, opponent=3), game(year, 8)))
        # In each season, the two-game week improves by three and the
        # one-game week worsens by six. The per-game mean is zero.
        result = _Comparison(games).report(("candidate", [17, 0] + [20, 20, 11] * 4), [17] * len(games))
        self.assertEqual(result["n"], 12)
        self.assertEqual(result["mae_change"], 0)
        self.assertLess(result["paired_ci_95"][0], 0)
        self.assertGreater(result["paired_ci_95"][1], 0)
        self.assertFalse(result["retain_for_validation"])

    def test_positive_retention_gate_requires_complete_holdouts(self):
        games = [game(2016, 1)] + [game(year, day) for year in HOLDOUT_SEASONS for day in (1, 8)]
        comparison = _Comparison(games)
        self.assertTrue(comparison.report(("good", [20] * 9), [19] * 9)["retain_for_validation"])
        self.assertFalse(comparison.report(("small", [19.01] * 9), [19] * 9)["retain_for_validation"])
        with self.assertRaises(ValueError):
            _Comparison(games[:-2])

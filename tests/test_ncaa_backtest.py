from dataclasses import replace
import unittest

from ncaa_archive import BoxScore, Game, RankPair
from ncaa_backtest import HOLDOUT_SEASONS, model_game, primary_games, rank_gap


class BacktestBridgeTests(unittest.TestCase):
    def test_archive_orientation_reconciles_scores_site_and_ranks(self):
        box_a = BoxScore(29, 58, 8, 22, 10, 12, 5, 22, 12, 13, 3, 3, 8)
        box_b = box_a._replace(fga=44)
        game = Game(2025, 22, "regular", 200, 100, 76, 65, "H", 0, box_a, box_b)
        normalized = model_game(game)
        self.assertEqual(normalized.key, (2025, 22, 100, 200))
        self.assertEqual((normalized.a_home, normalized.margin), (-1, -11))
        self.assertAlmostEqual(normalized.possessions_a, 57.7)
        self.assertAlmostEqual(normalized.possessions_b, 71.7)
        self.assertEqual(rank_gap(game, RankPair(21, 3, 14)), -11)

        swapped = replace(game, a_team_id=100, b_team_id=200, a_score=65, b_score=76,
                          a_location="A", a_stats=box_b, b_stats=box_a)
        self.assertEqual(model_game(swapped), normalized)
        self.assertEqual(rank_gap(swapped, RankPair(21, 14, 3)), -11)
        for day in (22, 23):
            with self.assertRaisesRegex(ValueError, "ranking day"):
                rank_gap(swapped, RankPair(day, 14, 3))

    def test_primary_games_exclude_2026_and_preserve_score_only_rows(self):
        empty = BoxScore(*([0] * 13))
        source = Game(2021, 2, "regular", 100, 200, 71, 60, "N", 0, empty, empty)
        rows = [replace(source, season=season) for season in range(2021, 2027)]
        selected = primary_games(reversed(rows))
        self.assertEqual({row.season for row in selected}, {2021, *HOLDOUT_SEASONS})
        self.assertIsNone(model_game(source).possessions_a)
        self.assertEqual(model_game(source).margin, 11)
        with self.assertRaisesRegex(ValueError, "four primary"):
            primary_games(rows[:4])

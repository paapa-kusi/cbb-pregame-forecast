import unittest
from datetime import date

from historical import Game, walk_forward

class HistoricalTests(unittest.TestCase):
    def test_current_day_is_held_back_as_a_group(self):
        games = [Game(str(n), date(2025, 1, day), "1", "2", margin, False)
                 for n, (day, margin) in enumerate([(1, 3), (2, 5), (3, 20), (3, -30)])]
        a = walk_forward(games, date(2025, 1, 3), min_history=2)
        games[-1] = Game("3", date(2025, 1, 3), "1", "2", 200, False)
        b = walk_forward(games, date(2025, 1, 3), min_history=2)
        self.assertEqual(a[0].predictions, b[0].predictions)
        self.assertEqual(a[0].predictions, a[1].predictions)
        self.assertEqual(a[0].predictions["home_edge"], 4)

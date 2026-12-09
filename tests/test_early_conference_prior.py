"""Synthetic conference-prior regression checks."""

import unittest

from benchmarks.early_conference_prior import centers, margins
from ncaa_walkforward import Game, _days, _elo_margins


class ConferencePriorTest(unittest.TestCase):
    def test_only_other_rated_prior_season_conference_members_count(self):
        ratings = {1: (10, 2015), 2: (-2, 2015), 3: (100, 2014),
                   4: (3, 2015), 5: (7, 2015), 6: (12, 2015)}
        affiliations = {(2015, 1): 'A', (2015, 2): 'A', (2014, 3): 'A',
                        (2016, 2): 'B', (2015, 4): 'ind', (2015, 5): 'ind'}
        self.assertEqual(centers(ratings, affiliations, 2015), {1: -2, 2: 10})

    def test_rollover_and_same_day_batch(self):
        def game(year, a, b, score):
            return Game(year, 0, a, b, 0, score, 50, None, None)
        games = [game(2015, 1, 3, 70), game(2015, 2, 4, 60),
                 game(2016, 1, 4, 80), game(2016, 2, 4, 55), game(2017, 3, 5, 55)]
        days = _days(games)
        affiliations = {(2015, 1): 'A', (2015, 2): 'A'}
        self.assertEqual(list(margins(days, affiliations, 0).values()),
                         list(_elo_margins(days, 0.1, 0.75)))
        self.assertEqual(list(margins(days, affiliations, 1).values()),
                         [0, 0, 2.5, 2, -1.125])

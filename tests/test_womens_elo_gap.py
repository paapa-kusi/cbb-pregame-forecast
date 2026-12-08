import unittest

from benchmarks.womens_elo_gap import (
    Record, analyze, common_support, cut_points, decompose, league_records,
    mean_strength, mismatch_type, season_week_draws, venue_class, verdict,
)
from ncaa_scorecard import HOLDOUT_SEASONS
from ncaa_walkforward import Game, Parameters


def record(season, day, gap, a_home=1, elo_error=5.0, eff_error=6.0):
    return Record(season, day, a_home, gap, gap, elo_error, eff_error)


class DecompositionTests(unittest.TestCase):
    def test_pure_composition_has_no_within_type_term(self):
        # Same per-type advantage in both leagues; women play more type-1 games.
        men = {0: (80, 80 * 0.2), 1: (20, 20 * 1.0)}
        women = {0: (40, 40 * 0.2), 1: (60, 60 * 1.0)}
        result = decompose(men, women, (0, 1))
        self.assertAlmostEqual(result["within_type"], 0)
        self.assertAlmostEqual(result["composition"], result["gap"])
        self.assertAlmostEqual(result["gap"], (0.08 + 0.6) - (0.16 + 0.2))
        self.assertAlmostEqual(result["composition_share"], 1)

    def test_pure_within_type_has_no_composition_term(self):
        men = {0: (50, 50 * 0.2), 1: (50, 50 * 0.4)}
        women = {0: (50, 50 * 0.6), 1: (50, 50 * 0.8)}
        result = decompose(men, women, (0, 1))
        self.assertAlmostEqual(result["composition"], 0)
        self.assertAlmostEqual(result["within_type"], 0.4)

    def test_terms_add_up_and_empty_types_are_refused(self):
        men = {0: (70, 7.0), 1: (30, 12.0), 2: (5, -1.0)}
        women = {0: (35, 14.0), 1: (65, 39.0), 2: (9, 4.0)}
        result = decompose(men, women, (0, 1, 2))
        self.assertAlmostEqual(result["composition"] + result["within_type"], result["gap"])
        self.assertIsNone(decompose(men, {0: (1, 1.0)}, (0, 1)))

    def test_venue_is_oriented_to_the_rating_favorite(self):
        self.assertEqual(venue_class(3.0, 1), "favorite_home")
        self.assertEqual(venue_class(3.0, -1), "favorite_away")
        self.assertEqual(venue_class(-3.0, -1), "favorite_home")
        self.assertEqual(venue_class(-3.0, 1), "favorite_away")
        self.assertEqual(venue_class(0.0, -1), "favorite_home")
        self.assertEqual(venue_class(9.0, 0), "neutral")
        self.assertEqual(mismatch_type(record(2022, 1, -12.0, -1), (5.0, 10.0)), (2, "favorite_home"))
        self.assertEqual(mismatch_type(record(2022, 1, 5.0, 0), (5.0, 10.0)), (1, "neutral"))

    def test_mean_strength_does_not_cancel_opposing_favorites(self):
        game = Record(2022, 1, 1, 12.0, -8.0, 5.0, 6.0)
        self.assertEqual(mean_strength(game), 10.0)
        self.assertEqual(mismatch_type(game, (5.0, 9.0), strength=mean_strength), (2, "favorite_home"))

    def test_support_uses_both_leagues_counts_only(self):
        self.assertEqual(common_support({"a": 100, "b": 500, "c": 99}, {"a": 100, "b": 50, "c": 900}), ("a",))

    def test_cut_points_are_lower_nearest_rank(self):
        self.assertEqual(cut_points(range(11), (.5, .95)), (5, 9))


class OutcomeBlindTests(unittest.TestCase):
    def _games(self, holdout_margin):
        games = []
        for year in (2015, 2016, 2017, *HOLDOUT_SEASONS):
            for day in (1, 8, 15):
                margin = holdout_margin if (year == HOLDOUT_SEASONS[-1] and day == 15) else 4 + day
                games.append(Game(year, day, 1, 2, 1, 60 + margin, 60, 70, 70))
                games.append(Game(year, day, 3, 4, 0, 60, 60 + day, 70, 70))
        return games

    def test_last_day_outcomes_cannot_move_cuts_types_or_support(self):
        params = Parameters(.1, 1, 5)
        base = list(league_records(self._games(10), params))
        changed = list(league_records(self._games(80), params))
        # Pregame gaps are identical; only the evaluated last-day errors differ.
        self.assertEqual([r.elo_gap for r in base], [r.elo_gap for r in changed])
        self.assertNotEqual([r.elo_error for r in base], [r.elo_error for r in changed])
        a = analyze(base, base, quantiles=(.5,), intervals=False, minimum=1)
        b = analyze(changed, changed, quantiles=(.5,), intervals=False, minimum=1)
        self.assertEqual(a["cut_points"], b["cut_points"])
        self.assertEqual([(t["magnitude_bin"], t["venue"]) for t in a["by_type"]],
                         [(t["magnitude_bin"], t["venue"]) for t in b["by_type"]])
        self.assertTrue(a["by_type"])

    def test_week_draws_stay_inside_seasons_and_are_seeded(self):
        keys = {(2022, 0), (2022, 1), (2023, 0), (2023, 5), (2023, 6)}
        draws = season_week_draws(keys, draws=50, seed=7)
        self.assertEqual(draws, season_week_draws(keys, draws=50, seed=7))
        for draw in draws:
            self.assertEqual([k[0] for k in draw], [2022] * 2 + [2023] * 3)

    def test_verdict_requires_an_interval_clear_of_one_half(self):
        def primary(share, ci):
            return {"point": {"composition_share": share}, "intervals": {"composition_share": ci}}
        sens = {"s": {"point": {"composition_share": .2}}}
        self.assertEqual(verdict(primary(.2, (.1, .4)), sens), {"label": "mostly_within_type", "robust": True})
        self.assertEqual(verdict(primary(.45, (.3, .6)), sens)["label"], "inconclusive")
        self.assertEqual(verdict(primary(.8, (.6, .9)), sens), {"label": "mostly_composition", "robust": False})


if __name__ == "__main__":
    unittest.main()

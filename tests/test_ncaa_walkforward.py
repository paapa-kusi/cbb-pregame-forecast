"""Generated fixtures exercise the normalized contract and temporal boundaries."""

from dataclasses import replace
import unittest

from ncaa_walkforward import Game, Parameters, evaluate, fit, predict


def game(day, a=1, b=2, *, season=2020, site=0, scores=(100, 50), poss=(100, 100)):
    return Game(season, day, a, b, site, *scores, *poss)


class WalkForwardTests(unittest.TestCase):
    def setUp(self):
        self.params = Parameters(elo_k=0.1, elo_carry=0.5, ridge=5.0)

    def test_identity_and_site_orientation(self):
        home_win = game(1, site=-1, scores=(50, 60))
        away = game(2, site=-1)
        neutral = game(2, 1, 3)
        home = game(2, 2, 3, site=1)
        rows = predict([home, neutral, away, home_win], self.params)
        self.assertEqual(list(rows), [(2020, 1, 1, 2), (2020, 2, 1, 2),
                                      (2020, 2, 1, 3), (2020, 2, 2, 3)])
        self.assertEqual(rows[away.key].site_edge, -10)
        self.assertEqual(rows[neutral.key].site_edge, 0)
        self.assertEqual(rows[home.key].site_edge, 10)
        self.assertTrue(all(row.zero == 0 for row in rows.values()))

    def test_elo_batches_residuals_and_regresses_across_gaps(self):
        first, second = game(1), game(1, 1, 3)
        next_day = game(2, 1, 4)
        next_season = game(1, 1, 4, season=2021)
        after_gap = game(1, 2, 5, season=2022)
        rows = predict([after_gap, next_season, second, next_day, first], self.params)
        self.assertEqual(rows[first.key].elo, 0)
        self.assertEqual(rows[second.key].elo, 0)
        self.assertEqual(rows[next_day.key].elo, 10)
        self.assertEqual(rows[next_season.key].elo, 9)
        self.assertEqual(rows[after_gap.key].elo, -1.25)

    def test_ridge_two_team_solution_and_side_specific_possessions(self):
        first, rematch = game(1), game(2)
        self.assertAlmostEqual(predict([first, rematch], self.params)[rematch.key].efficiency,
                               100 / 7, places=6)
        equal_rates = replace(first, possessions_b=50)
        self.assertAlmostEqual(predict([equal_rates, rematch], self.params)[rematch.key].efficiency,
                               0.0)

    def test_ridge_strength_and_tempo_use_opponents(self):
        first = game(1, 1, 2, scores=(100, 50))
        second = game(1, 2, 3, scores=(60, 60), poss=(60, 60))
        target = game(2)
        # Keep both efficiency rates for game 2 fixed while changing its pace.
        slower = replace(second, score_a=40, score_b=40, possessions_a=40, possessions_b=40)
        base = predict([first, second, target], self.params)[target.key]
        changed = predict([first, slower, target], self.params)[target.key]
        # The three-team ridge equations give a 325/24 rate gap in both
        # cases. Adjusted pace for teams 1 and 2 is 250/3 and 75, respectively.
        self.assertAlmostEqual(base.efficiency, 1625 / 144, places=6)
        self.assertAlmostEqual(changed.efficiency, 325 / 32, places=6)

    def test_ridge_starts_fresh_each_season(self):
        first = game(1)
        opener = game(1, season=2021)
        rows = predict([first, opener], self.params)
        self.assertEqual(rows[opener.key].efficiency, 0.0)
        self.assertGreater(rows[opener.key].elo, 0.0)

    def test_same_day_and_future_outcomes_do_not_change_predictions(self):
        first, target = game(1, site=1), game(2)
        same = game(2, 1, 3, site=-1)
        later, future = game(3, site=1), game(4, 1, 4)
        original = [first, target, same, later, future]
        baseline = predict(original, self.params)
        self.assertEqual(baseline, predict(reversed(original), self.params))
        changed = predict([
            first, replace(target, score_a=1), replace(same, score_b=200, possessions_b=74),
            later, replace(future, score_b=200),
        ], self.params)
        future_only = predict(original[:-1] + [replace(future, score_a=200)], self.params)
        for row in original:
            self.assertEqual(baseline[row.key], future_only[row.key])
        for earlier in (first, target, same):
            self.assertEqual(baseline[earlier.key], changed[earlier.key])
        self.assertNotEqual(baseline[later.key].site_edge, changed[later.key].site_edge)
        self.assertNotEqual(baseline[later.key].elo, changed[later.key].elo)
        self.assertNotEqual(baseline[later.key].efficiency, changed[later.key].efficiency)

    def test_holdout_tuning_is_frozen_and_holdout_state_updates(self):
        train = [game(day, season=season, site=1)
                 for season in (2019, 2020) for day in (1, 2, 3)]
        years = (2021, 2022, 2023)
        holdout = [game(day, season=season, site=1)
                   for season in years for day in (1, 2)]
        params, forecasts = evaluate(train + holdout, years)
        changed = [replace(row, score_a=10, possessions_b=75) for row in holdout]
        other_params, other_forecasts = evaluate(reversed(train + changed), reversed(years))
        self.assertEqual(params, fit(train))
        self.assertEqual(params, other_params)
        self.assertEqual(set(forecasts), {row.key for row in holdout})
        self.assertEqual(forecasts[holdout[0].key], other_forecasts[holdout[0].key])
        self.assertNotEqual(forecasts[holdout[1].key], other_forecasts[holdout[1].key])

    def test_tuning_is_deterministic_and_uses_training_errors(self):
        fast = [game(day) for day in range(1, 5)]
        ties = [replace(row, score_b=row.score_a) for row in fast]
        self.assertEqual(fit(fast), fit(reversed(fast)))
        self.assertGreater(fit(fast).elo_k, fit(ties).elo_k)
        self.assertLess(fit(fast).ridge, 40.0)

    def test_invalid_contract_and_split(self):
        valid = game(1)
        for fields in ({"team_b": 1}, {"a_home": 2}, {"day": -1}, {"score_a": -1},
                       {"possessions_b": 0}, {"possessions_a": float("nan")}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                replace(valid, **fields)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            predict([valid, replace(valid, score_a=42)], self.params)
        with self.assertRaises(ValueError):
            fit([])
        with self.assertRaises(ValueError):
            Parameters(0.1, 0.5, 0.0)
        with self.assertRaises(ValueError):
            evaluate([valid], (2020,))
        rows = [game(1, season=year) for year in range(2020, 2025)]
        with self.assertRaisesRegex(ValueError, "latest"):
            evaluate(rows, (2021, 2022, 2023))

    def test_site_baseline_freezes_while_holdout_state_updates(self):
        train = [game(1, season=2021, site=1, scores=(80, 60))]
        holdout = [game(day, season=year, site=1, scores=(120, 60))
                   for year in (2022, 2023, 2024) for day in (1, 2)]
        _, rows = evaluate(train + holdout, (2022, 2023, 2024))
        self.assertEqual({row.site_edge for row in rows.values()}, {20})
        self.assertNotEqual(rows[holdout[0].key].elo, rows[holdout[1].key].elo)

    def test_score_only_rows_update_elo_without_polluting_efficiency(self):
        prior = game(1, poss=(None, None))
        target = game(2)
        row = predict([prior, target], self.params)[target.key]
        self.assertGreater(row.elo, 0)
        self.assertEqual(row.efficiency, 0)

    def test_pregame_venue_effect_is_removed_from_observed_efficiency(self):
        train = game(1, season=2020, site=1, scores=(80, 60))
        home = game(1, season=2021, site=1, scores=(80, 60))
        neutral = game(2, season=2021, site=0)
        self.assertAlmostEqual(predict([train, home, neutral], self.params)[neutral.key].efficiency, 0)

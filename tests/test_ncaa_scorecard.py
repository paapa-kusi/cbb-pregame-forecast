"""Synthetic fixtures for the adapter-independent retrospective scorecard."""

import json
import unittest

from ncaa_scorecard import fit_scorecard, score_seasons


def game(season, key, final=8, models=None, ranks=None, close=None):
    return {
        "season": season, "game_key": key, "final_margin": final,
        "model_margins": models or {}, "rank_gaps": ranks or {},
        "closing_margin": close,
    }


def training():
    ordinal = [game(2019, i, final=4 * i, ranks={"A": i, "B": i, "C": i})
               for i in (-3, -2, -1, 1, 2, 3)]
    calibration = [
        game(2021, i, final=4 * i, models={"m": 5 * i, "zero": 0},
             ranks={"A": i, "B": i, "C": i}, close=500)
        for i in (-3, -2, -1, 1, 2, 3)
    ]
    return ordinal, calibration


class ScorecardTests(unittest.TestCase):
    def test_fits_use_disjoint_training_blocks_and_ignore_market(self):
        ordinal, calibration = training()
        fitted = fit_scorecard(ordinal, calibration)
        self.assertEqual(fitted["ordinal"]["A"], {"n": 6, "slope": 4})
        self.assertEqual(fitted["calibration"]["ordinals"]["A"]["n"], 6)
        self.assertEqual(fitted["calibration"]["models"]["m"]["scale"], 2)
        for row in calibration:
            row["closing_margin"] = -500
        self.assertEqual(fitted, fit_scorecard(ordinal, calibration))
        frozen = json.dumps(fitted, sort_keys=True)
        held = [game(2022, "private key", models={"m": 8}, ranks={"A": 2})]
        first = score_seasons(held, fitted, seasons=(2022,))
        held[0]["final_margin"] = -8
        second = score_seasons(held, fitted, seasons=(2022,))
        self.assertNotEqual(first["models"]["pooled"], second["models"]["pooled"])
        self.assertEqual(json.dumps(fitted, sort_keys=True), frozen)
        self.assertNotIn("private key", json.dumps(first))
        with self.assertRaises(ValueError):
            fit_scorecard(ordinal, [*calibration, *held])
        with self.assertRaises(ValueError):
            fit_scorecard(ordinal, [*calibration, ordinal[0]])

    def test_coverage_floor_is_per_season_and_secondary_selection_is_coverage_only(self):
        fitted = fit_scorecard(*training())
        held = [
            game(season, i, ranks={
                **({"A": 2} if i < 180 else {}),
                **({"B": 2} if i >= 20 else {}),
                **({"C": 2} if i < (100 if season == 2022 else 120) else {}),
            })
            for season in (2022, 2023) for i in range(200)
        ]
        result = score_seasons(held, fitted, seasons=(2022, 2023))
        self.assertEqual(result["coverage"]["ordinals"]["A"][2022]["rate"], .9)
        all_systems = result["ordinals"]["all"]
        self.assertEqual(all_systems["matched"], {2022: 80, 2023: 100})
        self.assertIsNone(all_systems["brier_rank"])
        secondary = result["ordinals"]["secondary"]
        self.assertEqual(secondary["matched"], {2022: 160, 2023: 160})
        self.assertEqual(secondary["excluded"], {"C": "coverage_below_90_percent"})
        self.assertEqual(secondary["brier_rank"], {"A": 1, "B": 1})
        self.assertEqual(secondary["scores"]["by_season"][2023]["A"]["n"], 160)
        self.assertEqual(
            secondary["brier_rank"],
            score_seasons(reversed(held), fitted, seasons=(2022, 2023))
            ["ordinals"]["secondary"]["brier_rank"],
        )
        empty_season = score_seasons(held, fitted, seasons=(2022, 2023, 2024))
        self.assertIsNone(empty_season["ordinals"]["secondary"]["brier_rank"])

    def test_brier_order_and_inventory_include_systems_with_no_holdout_rows(self):
        fitted = fit_scorecard(*training())
        held = [game(2022, i, ranks={"A": 2, "B": 2, "C": -2}) for i in range(100)]
        result = score_seasons(held, fitted, seasons=(2022,), systems=("absent",))
        self.assertEqual(result["coverage"]["ordinals"]["absent"][2022]["missing"], 100)
        self.assertIsNone(result["ordinals"]["all"]["brier_rank"])
        self.assertEqual(result["ordinals"]["secondary"]["brier_rank"], {"A": 1, "B": 1, "C": 3})
        self.assertEqual(result["market"]["closing"]["pooled"]["n"], 0)

    def test_absolute_floor_and_unavailable_calibration(self):
        ordinal, calibration = training()
        fitted = fit_scorecard(ordinal, calibration[:4])
        held = [game(2022, i, models={"new": 0}, ranks={"A": 2}) for i in range(99)]
        result = score_seasons(held, fitted, seasons=(2022,), systems=("A",))
        self.assertIsNone(result["ordinals"]["all"]["scores"])
        self.assertEqual(result["ordinals"]["all"]["matched"], {2022: 99})
        model = result["models"]["pooled"]["new"]
        self.assertEqual((model["n"], model["mae"], model["winner_accuracy"]), (99, 8, .5))
        self.assertEqual(model["probability_n"], 0)
        self.assertIsNone(model["log_loss"])
        held.append(game(2022, 99, models={"new": 0}, ranks={"A": 2}))
        result = score_seasons(held, fitted, seasons=(2022,), systems=("A",))
        self.assertEqual(result["ordinals"]["all"]["scores"]["pooled"]["A"]["n"], 100)
        self.assertIsNone(result["ordinals"]["all"]["brier_rank"])

    def test_market_and_probability_denominators(self):
        fitted = fit_scorecard(*training())
        held = [
            game(2022, 1, final=8, models={"m": 8, "zero": 0}, close=0),
            game(2022, 2, final=2, models={"m": 10, "zero": 0}, close=6),
            game(2022, 3, final=4, models={"m": 8, "zero": 0}, close=4),
            game(2022, 4, final=-8, models={"m": -4, "zero": 0}, close=-4),
            game(2022, 5, final=5, models={"m": 5, "zero": 0}),
            game(2022, 6, final=3, models={"m": 3}, close=2),
        ]
        result = score_seasons(held, fitted, seasons=(2022,))
        model = result["models"]["pooled"]["m"]
        self.assertEqual(model["n"], 5)
        self.assertEqual(model["mae"], 3.2)
        self.assertAlmostEqual(model["rmse"], (96 / 5) ** .5)
        self.assertEqual(model["winner_accuracy"], 1)
        self.assertEqual(model["probability_n"], 5)
        self.assertEqual(sum(b["n"] for b in model["reliability"]), 5)
        self.assertEqual(result["models"]["pooled"]["zero"]["brier"], .25)
        self.assertAlmostEqual(result["models"]["pooled"]["zero"]["log_loss"], .69314718056)
        market = result["market"]
        self.assertEqual(market["coverage"][2022]["available"], 5)
        self.assertEqual(market["coverage"][2022]["missing"], 1)
        self.assertEqual(market["scores"]["pooled"]["m"]["n"], 4)
        closing = market["closing"]["pooled"]
        self.assertEqual((closing["n"], closing["probability_n"]), (4, 0))
        self.assertIsNone(closing["brier"])
        ats = market["ats"]["pooled"]["m"]
        self.assertEqual([ats[k] for k in ("wins", "losses", "pushes", "no_bets", "decided")],
                         [1, 1, 1, 1, 2])
        self.assertEqual(ats["break_even"], .524)
        self.assertEqual(ats["vs_break_even"], "inconclusive")
        self.assertIsNone(market["clv"])

    def test_week_intervals_preserve_points_and_share_draws(self):
        fitted = fit_scorecard(*training())
        held = [
            dict(game(season, week, final=(week + 1) * (-1)**week, models={"m": 0, "zero": 0}, ranks={"A": 0}),
                 day_num=week * 7)
            for season in (2022, 2023)
            for week in range(10)
        ]
        options = {"seasons": (2022, 2023)}
        baseline = score_seasons(held, fitted, **options)["models"]["pooled"]
        scored = score_seasons(held, fitted, intervals=True, **options)
        reversed_scores = score_seasons(reversed(held), fitted, intervals=True, **options)
        self.assertEqual(scored, reversed_scores)
        self.assertEqual(scored["interval_method"]["block_days"], 7)
        models = scored["models"]["pooled"]
        self.assertEqual(models["m"]["ci_95"], models["zero"]["ci_95"])
        for name, score in models.items():
            score = score.copy()
            ci = score.pop("ci_95")
            self.assertEqual(score, baseline[name])
            self.assertEqual(ci["n_blocks"], 20)
            self.assertLess(ci["mae"][0], score["mae"])
            self.assertGreater(ci["mae"][1], score["mae"])
            self.assertEqual(ci["brier"], (.25, .25))
            rate = ci["calibration"][2]
            self.assertEqual(rate["n_blocks"], 20)
            self.assertLess(rate["observed_rate"][0], .5)
            self.assertGreater(rate["observed_rate"][1], .5)
            self.assertIsNone(ci["calibration"][0]["observed_rate"])

    def test_intervals_resample_weeks_within_seasons_and_count_games(self):
        fitted = fit_scorecard(*training())
        held = [
            dict(game(season, (week, repeat), final=error, models={"m": 0}), day_num=week * 7)
            for season, error, repetitions in ((2022, 1, 2), (2023, 9, 1))
            for week in range(8)
            for repeat in range(repetitions)
        ]
        model = score_seasons(held, fitted, seasons=(2022, 2023), intervals=True)["models"]["pooled"]["m"]
        self.assertEqual(model["n"], 24)
        self.assertEqual(model["mae"], 11/3)
        self.assertEqual(model["ci_95"]["mae"], (11/3, 11/3))
        self.assertEqual(model["ci_95"]["rmse"], (model["rmse"], model["rmse"]))
        self.assertIsNone(model["ci_95"]["calibration"][2]["observed_rate"])

    def test_week_intervals_withhold_small_samples_and_require_days(self):
        fitted = fit_scorecard(*training())
        held = [dict(game(2022, i, models={"new": 0}), day_num=i) for i in range(15)]
        result = score_seasons(held, fitted, seasons=(2022,), intervals=True)
        ci = result["models"]["pooled"]["new"]["ci_95"]
        self.assertEqual(ci["n_blocks"], 3)
        self.assertIsNone(ci["mae"])
        self.assertIsNone(ci["calibration"])
        for bad_day in (-1, True, None, 1.5):
            with self.subTest(bad_day=bad_day), self.assertRaisesRegex(ValueError, "day_num"):
                score_seasons([dict(held[0], day_num=bad_day)], fitted, seasons=(2022,), intervals=True)

    def test_duplicate_game_identity_is_rejected(self):
        fitted = fit_scorecard(*training())
        row = game(2022, 1)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            score_seasons([row, row], fitted, seasons=(2022,))


if __name__ == "__main__":
    unittest.main()

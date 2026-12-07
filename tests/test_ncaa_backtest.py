from array import array
from dataclasses import replace
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from ncaa_archive import Archive, BoxScore, Game, RankIndex, RankPair, load_archive
from ncaa_backtest import HOLDOUT_SEASONS, model_game, primary_games, rank_gap, retrospective
from ncaa_walkforward import predict
from test_ncaa_archive import RESULT_COLUMNS, result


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

    def test_integrated_report_uses_the_same_games_for_models_and_ordinal_systems(self):
        box = BoxScore(29, 58, 8, 22, 10, 12, 5, 22, 12, 13, 3, 3, 8)
        years = (2016, 2017, *HOLDOUT_SEASONS, 2026)
        games = tuple(Game(year, day, "regular", 100, 200, 71, 60, "H", 0, box, box)
                      for year in years for day in range(1, 101))
        ratings = RankIndex({(year, team): {"fixture": (array("I", [0]), array("I", [rank]))}
                             for year in years for team, rank in ((100, 1), (200, 2))})
        report = retrospective(Archive({}, games, ratings))
        self.assertEqual(report["eligible"], dict.fromkeys(HOLDOUT_SEASONS, 100))
        self.assertEqual(report["models"]["pooled"]["elo"]["n"], 400)
        comparison = report["ordinals"]["all"]
        self.assertEqual(comparison["matched"], report["eligible"])
        self.assertEqual(comparison["scores"]["pooled"]["fixture"]["n"], 400)
        self.assertEqual(comparison["model_scores"]["pooled"]["elo"]["n"], 400)
        self.assertIn("model:elo", comparison["combined_brier_rank"])
        self.assertIn("ordinal:fixture", comparison["combined_brier_rank"])
        self.assertNotIn("game_key", json.dumps(report))
        self.assertEqual(report["market"]["closing"]["pooled"]["n"], 0)

        index = {(year, team): {"fixture": (array("I", [0]), array("I", [rank]))}
                 for year in years for team, rank in ((100, 1), (200, 2))}
        index[(2026, 100)]["future_only"] = (array("I", [0]), array("I", [1]))
        extended = retrospective(Archive({}, games, RankIndex(index)))
        self.assertEqual(extended["ordinals"], report["ordinals"])
        self.assertEqual(extended["ordinal_archive_inventory"], ["fixture", "future_only"])


class LeagueBacktestTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        with (self.root / "MMasseyOrdinals.csv").open("w", encoding="utf-8") as stream:
            stream.write("Season,RankingDayNum,SystemName,TeamID,OrdinalRank\n")

    def write_league(self, league, home_margin, changed=None):
        games = []
        for year in (2016, 2017, *HOLDOUT_SEASONS, 2026):
            for day in range(1, 7):
                for visitor in ((1002, 1003) if day == 2 else (1002,)):
                    row = result(year, day, 1001, visitor, "H")
                    row[3] = row[5] + (home_margin if (year, day, visitor) != changed else 70)
                    games.append(row)
        files = (
            ("Teams", ("TeamID", "TeamName"), tuple((i, "Fixture") for i in (1001, 1002, 1003))),
            ("RegularSeasonDetailedResults", RESULT_COLUMNS, games),
            ("NCAATourneyDetailedResults", RESULT_COLUMNS, ()),
        )
        for stem, header, rows in files:
            with (self.root / f"{league}{stem}.csv").open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(header)
                writer.writerows(rows)

    def run_report(self, league):
        forecasts = {}

        def record(games, parameters):
            output = predict(games, parameters)
            forecasts.update(output)
            return output

        with patch("ncaa_backtest.predict", side_effect=record):
            report = retrospective(load_archive(self.root, league=league))
        return report, forecasts

    def test_league_models_fit_separately_and_respect_the_same_cutoffs(self):
        for league, home_margin in (("M", 4), ("W", 13)):
            with self.subTest(league=league):
                self.write_league(league, home_margin)
                initial, earlier = self.run_report(league)
                self.assertAlmostEqual(initial["frozen_parameters"]["site_edge"], home_margin)
                self.assertEqual(initial["eligible"], dict.fromkeys(HOLDOUT_SEASONS, 7))
                self.assertEqual({row["n"] for row in initial["models"]["pooled"].values()}, {28})

                for changed in ((2022, 2, 1002), (2022, 5, 1002)):
                    self.write_league(league, home_margin, changed)
                    altered, later = self.run_report(league)
                    self.assertEqual(altered["frozen_parameters"], initial["frozen_parameters"])
                    cutoff = changed[:2]
                    self.assertEqual({key: value for key, value in earlier.items() if key[:2] <= cutoff},
                                     {key: value for key, value in later.items() if key[:2] <= cutoff})
                    self.assertNotEqual(earlier, later)

    def test_cli_preserves_default_mens_output_and_hashes_womens_members_only(self):
        self.write_league("M", 4)
        self.write_league("W", 13)
        cli = Path(__file__).resolve().parents[1] / "ncaa_backtest.py"

        def run(source, *args):
            return subprocess.check_output([sys.executable, "-B", str(cli), str(source), *args])

        self.assertEqual(run(self.root), run(self.root, "--league", "M"))

        for league in ("M", "W"):
            with self.subTest(league=league):
                report = json.loads(run(self.root, "--league", league, "--intervals"))
                self.assertEqual(report["interval_method"]["block_days"], 7)
                zero = report["models"]["pooled"]["zero"]
                self.assertEqual(zero["n"], 28)
                self.assertEqual(zero["ci_95"]["n_blocks"], 4)
                self.assertIsNone(zero["ci_95"]["mae"])
        output = json.loads(run(self.root, "--league", "W"))
        self.assertEqual(output["league"], "W")
        self.assertEqual(output["ordinal_status"], "not_in_competition_archive")
        self.assertEqual(output["ordinal_archive_inventory"], [])
        self.assertIsNone(output["ordinals"]["all"]["combined_brier_rank"])
        self.assertEqual(set(output["source"]["sha256"]),
                         {"WTeams.csv", "WRegularSeasonDetailedResults.csv", "WNCAATourneyDetailedResults.csv"})

        zipped = self.root / "fixture.zip"
        with ZipFile(zipped, "w") as archive:
            for member in self.root.glob("W*.csv"):
                archive.write(member, member.name)
        zip_report = json.loads(run(zipped, "--league", "W"))
        self.assertEqual(set(zip_report.pop("source")["sha256"]), {"zip"})
        output.pop("source")
        self.assertEqual(zip_report, output)


class OrdinalPanelTests(unittest.TestCase):
    def test_panel_admission_uses_counts_in_each_season(self):
        from types import SimpleNamespace
        from ncaa_archive import RankCoverage
        from ncaa_backtest import _panel_coverage

        games = [SimpleNamespace(season=year) for year in range(2013, 2026)]

        def coverage(rows):
            year = rows[0].season
            counts = {"future": 0, "POM": 90, "SAG": 89 if year == 2013 else 100,
                      "MOR": 89 if year == 2025 else 100}
            return {code: RankCoverage(100, n, 100 - n) for code, n in counts.items()}

        ranks = SimpleNamespace(systems_in=lambda years: ("MOR", "POM", "SAG"), coverage=coverage)
        counts, admitted = _panel_coverage(games, ranks)
        self.assertTrue(all("future" not in year for year in counts.values()))
        self.assertEqual(admitted, ["POM"])
        with self.assertRaises(ValueError):
            _panel_coverage(games[1:], ranks)

    def test_panel_scores_only_whole_intersection_and_reports_paired_gap(self):
        from ncaa_backtest import _panel_rows, _score_panel

        def game(year, day, gaps):
            return dict(season=year, day_num=day, game_key=(year, day), final_margin=6, rank_gaps=gaps)

        years = (2017, *HOLDOUT_SEASONS)
        rows = [game(year, day, {"A": 1, "B": 2}) for year in years for day in range(100)]
        rows.append(game(2022, 101, {"A": 1}))
        elo = {row["game_key"]: 3 for row in rows}
        slopes = {"A": {"slope": 4}, "B": {"slope": 4}}
        projected = list(_panel_rows(rows, elo, slopes))
        self.assertEqual(len(projected), 500)
        holdout = [row for row in projected if row["season"] in HOLDOUT_SEASONS]
        coverage = {year: {"A": {"total": 110}} for year in HOLDOUT_SEASONS}
        report = _score_panel({"coverage": coverage}, projected[:100], holdout)
        self.assertEqual(report["models"]["pooled"]["composite"]["mae"], 0)
        self.assertEqual(report["paired_mae"]["composite"], {"n": 400, "mae_minus_elo": -3, "ci_95": (-3, -3)})
        self.assertEqual(_score_panel({"coverage": coverage}, projected[:100], holdout[1:])["withheld"],
                         "insufficient_common_games")

"""Synthetic CSV fixtures exercise the official layout and archive rules."""

import csv
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from ncaa_archive import load_archive


BOX_COLUMNS = "FGM FGA FGM3 FGA3 FTM FTA OR DR Ast TO Stl Blk PF".split()
RESULT_COLUMNS = ["Season", "DayNum", "WTeamID", "WScore", "LTeamID", "LScore",
                  "WLoc", "NumOT"] + [
    side + stat for side in ("W", "L") for stat in BOX_COLUMNS
]
RANK_COLUMNS = ["Season", "RankingDayNum", "SystemName", "TeamID", "OrdinalRank"]


def result(season, day, winner, loser, loc):
    return [season, day, winner, 71, loser, 58, loc, 0, *range(1, 14), *range(2, 15)]


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.write("MTeams", ["TeamID", "TeamName"], [(1001, "Fixture A"), (1002, "Fixture B")])
        self.write("MRegularSeasonDetailedResults", RESULT_COLUMNS,
                   [result(2025, 10, 1001, 1002, "H")])
        self.write("MNCAATourneyDetailedResults", RESULT_COLUMNS,
                   [result(2025, 136, 1002, 1001, "N")])
        self.write("MMasseyOrdinals", RANK_COLUMNS, [
            (2025, 9, "SYS", 1001, 1),
            (2025, 6, "SYS", 1002, 9),
            (2025, 6, "SYS", 1001, 3),
            (2025, 6, "SYS", 1001, 3),
            (2025, 10, "SYS", 1002, 4),
            (2025, 10, "SYS", 1001, 2),
            (2024, 9, "SY1", 1001, 5),
            (2024, 9, "SY1", 1002, 6),
            (2025, 5, "SY2", 1001, 7),
            (2025, 8, "SY2", 1002, 8),
        ])

    def write(self, stem, header, rows):
        with (self.root / (stem + ".csv")).open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            writer.writerow(header)
            writer.writerows(rows)

    def test_archive_preserves_phase_and_orients_without_outcome(self):
        archive = load_archive(self.root)
        game, tourney = archive.games
        self.assertEqual(archive.teams[1002], "Fixture B")
        self.assertEqual((game.season, game.day_num, game.phase), (2025, 10, "regular"))
        self.assertEqual((tourney.day_num, tourney.phase, tourney.a_location), (136, "tournament", "N"))
        self.assertEqual({game.a_team_id, game.b_team_id}, {1001, 1002})
        expected = (71, 58, "H", 1) if game.a_team_id == 1001 else (58, 71, "A", 2)
        self.assertEqual((game.a_score, game.b_score, game.a_location, game.a_stats.fgm), expected)
        self.write("MRegularSeasonDetailedResults", RESULT_COLUMNS,
                   [result(2025, 10, 1002, 1001, "A")])
        flipped = load_archive(self.root).games[0]
        self.assertEqual((game.a_team_id, game.b_team_id, game.a_location),
                         (flipped.a_team_id, flipped.b_team_id, flipped.a_location))
        self.assertEqual(game.margin, -flipped.margin)

    def test_rank_pair_uses_latest_shared_strictly_earlier_day(self):
        archive = load_archive(self.root)
        game, tourney = archive.games
        self.assertEqual(archive.ranks.latest_before(2025, 1001, "SYS", 10), (9, 1))
        pair = archive.ranks.pair_before(game, "SYS")
        self.assertEqual(pair.day_num, 6)
        self.assertEqual(archive.ranks.pair_before(tourney, "SYS").day_num, 10)
        self.assertEqual(dict(zip((game.a_team_id, game.b_team_id), (pair.a_rank, pair.b_rank))),
                         {1001: 3, 1002: 9})
        self.assertIsNone(archive.ranks.pair_before(game, "SY1"))
        self.assertIsNone(archive.ranks.pair_before(game, "SY2"))
        self.assertEqual(archive.ranks.systems, ("SY1", "SY2", "SYS"))
        coverage = archive.ranks.coverage(iter(archive.games))
        self.assertEqual(coverage["SYS"], (2, 2, 0))
        self.assertEqual(coverage["SY1"], (2, 0, 2))
        self.assertEqual(coverage["SY2"], (2, 0, 2))

    def test_rejects_conflicting_rank_duplicates(self):
        self.write("MMasseyOrdinals", RANK_COLUMNS, [
            (2025, 9, "SYS", 1001, 1), (2025, 9, "SYS", 1001, 2),
        ])
        with self.assertRaisesRegex(ValueError, "conflicting rank"):
            load_archive(self.root)

    def test_deduplicates_identical_results_and_rejects_conflicts(self):
        game = result(2025, 10, 1001, 1002, "H")
        self.write("MRegularSeasonDetailedResults", RESULT_COLUMNS, [game, game])
        self.assertEqual(len(load_archive(self.root).games), 2)
        self.write("MRegularSeasonDetailedResults", RESULT_COLUMNS,
                   [game, result(2025, 10, 1002, 1001, "A")])
        with self.assertRaisesRegex(ValueError, "conflicting game"):
            load_archive(self.root)

    def test_rejects_unknown_team_ids(self):
        self.write("MMasseyOrdinals", RANK_COLUMNS, [(2025, 9, "SYS", 1999, 1)])
        with self.assertRaisesRegex(ValueError, "unknown TeamID"):
            load_archive(self.root)

    def test_rejects_unclosed_quotes_and_empty_header_names(self):
        members = self.root / "MTeams.csv"
        for contents in ('TeamID,TeamName\n1001,"Unclosed\n1002,Fixture B\n',
                         "TeamID,TeamName,\n1001,Fixture A,\n"):
            with self.subTest(contents=contents):
                members.write_text(contents, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, r"MTeams\.csv"):
                    load_archive(self.root)

    def test_invalid_ordinal_diagnostic_does_not_include_row_values(self):
        self.write("MMasseyOrdinals", RANK_COLUMNS, [(2025, 9, "SYS", 1001, "Private fixture text")])
        with self.assertRaisesRegex(ValueError, r"MMasseyOrdinals\.csv:2: invalid OrdinalRank") as error:
            load_archive(self.root)
        self.assertIsNone(error.exception.__cause__)
        self.assertNotIn("Private fixture text", str(error.exception))

    def test_loads_official_member_names_from_zip_without_extracting(self):
        bundle = self.root / "fixture.zip"
        with ZipFile(bundle, "w") as archive:
            for path in self.root.glob("*.csv"):
                archive.write(path, arcname=path.name)
        loaded = load_archive(bundle)
        self.assertEqual(len(loaded.games), 2)
        self.assertEqual(loaded.ranks.pair_before(loaded.games[0], "SYS").day_num, 6)

    def test_womens_results_use_the_same_parser_without_mens_rankings(self):
        for suffix in ("Teams", "RegularSeasonDetailedResults", "NCAATourneyDetailedResults"):
            (self.root / f"W{suffix}.csv").write_bytes((self.root / f"M{suffix}.csv").read_bytes())
        men = load_archive(self.root)
        (self.root / "MMasseyOrdinals.csv").write_text("must not be opened", encoding="utf-8")
        women = load_archive(self.root, league="W")
        self.assertEqual(women.league, "W")
        self.assertEqual(women.games, men.games)
        self.assertEqual(women.teams, men.teams)
        self.assertEqual(women.ranks.systems, ())
        self.assertEqual(women.ranks.systems_in((2025,)), ())
        self.assertIsNone(women.ranks.pair_before(women.games[0], "SYS"))

    def test_rejects_unknown_league_before_opening_csv_files(self):
        with self.assertRaisesRegex(ValueError, "league must be M or W"):
            load_archive(self.root, league="../W")

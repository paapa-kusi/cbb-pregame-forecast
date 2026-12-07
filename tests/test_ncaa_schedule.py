"""Synthetic tests of archived rest and prior-venue-change features."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from benchmarks.ncaa_schedule import ScheduleFeature, load_game_cities, schedule_features
from ncaa_walkforward import Game


def game(day, team_a, team_b, season=2022):
    return Game(season, day, team_a, team_b, 0, 85, 75, 72, 72)


class ScheduleTests(TestCase):
    def test_rest_and_travel_use_two_earlier_games_per_side(self):
        games = [
            game(1, 1, 3), game(5, 1, 3), game(2, 2, 4), game(4, 2, 4),
            game(12, 1, 2), game(15, 1, 2),
        ]
        cities = dict(zip((row.key for row in games), (1, 2, 8, 8, 7, 9)))
        first = schedule_features(reversed(games), cities)
        self.assertEqual(first[games[4].key], ScheduleFeature(0, 1, True, True))
        self.assertEqual(first[games[5].key], ScheduleFeature(0, 0, True, True))
        cities[games[4].key] = 2
        second = schedule_features(games, cities)
        self.assertEqual(second[games[4].key], first[games[4].key])
        self.assertEqual(second[games[5].key], ScheduleFeature(0, -1, True, True))

    def test_current_day_and_later_results_cannot_enter_features(self):
        games = [
            game(2, 1, 3), game(4, 2, 4), game(5, 1, 4), game(5, 1, 2),
            game(7, 1, 2),
        ]
        cities = {row.key: i for i, row in enumerate(games, start=1)}
        first = schedule_features(games, cities)
        self.assertEqual(first[games[3].key], ScheduleFeature(2, 0, True, False))
        changed = [row for row in games if row.day < 7]
        cities[games[2].key] = 100
        self.assertEqual(schedule_features(changed, cities)[games[3].key], first[games[3].key])
        self.assertEqual(first[games[4].key], ScheduleFeature(0, 0, True, False))

    def test_season_boundaries_and_missing_venues_do_not_backfill(self):
        games = [
            game(2, 1, 3), game(3, 2, 4), game(4, 1, 3), game(5, 2, 4),
            game(6, 1, 2), game(2, 1, 2, 2023),
        ]
        cities = {row.key: 1 for row in games if row.day != 5}
        features = schedule_features(games, cities)
        self.assertEqual(features[games[4].key], ScheduleFeature(1, 0, True, False))
        self.assertEqual(features[games[5].key], ScheduleFeature(0, 0, False, False))

    def test_ambiguous_venue_rows_are_omitted_and_duplicates_agree(self):
        city_table = "CityID,City,State\n10,Example,TX\n11,Also Example,TX\n"
        games = (
            "Season,DayNum,WTeamID,LTeamID,CRType,CityID\n"
            "2022,6,2,1,Regular,10\n"
            "2022,6,1,2,Regular,10\n"
            "2022,7,2,1,Regular,10\n"
            "2022,7,2,1,Regular,11\n"
            "2022,7,2,1,Regular,10\n"
            "2022,8,2,1,Regular,12\n"
            "2022,9,2,1,Regular,11\n"
        )
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Cities.csv").write_text(city_table, encoding="utf-8")
            (root / "MGameCities.csv").write_text(games, encoding="utf-8")
            expected = {(2022, 6, 1, 2): 10, (2022, 9, 1, 2): 11}
            self.assertEqual(load_game_cities(root, "M"), expected)
            self.assertEqual(load_game_cities(root, "W"), {})
            zipped = root / "archive.zip"
            with ZipFile(zipped, "w") as archive:
                archive.writestr("Cities.csv", city_table)
                archive.writestr("WGameCities.csv", games)
            self.assertEqual(load_game_cities(zipped, "W"), expected)
            with self.assertRaises(ValueError):
                load_game_cities(zipped, "../invalid")

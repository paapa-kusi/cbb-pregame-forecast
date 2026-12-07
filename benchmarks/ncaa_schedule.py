"""Optional day-ordered schedule features for the NCAA archive ablations."""

from contextlib import nullcontext
from itertools import groupby
from pathlib import Path
from typing import NamedTuple
from zipfile import ZipFile

from ncaa_archive import LEAGUES, _int, _rows
from ncaa_walkforward import _ordered


class ScheduleFeature(NamedTuple):
    rest: int
    travel: int
    rest_available: bool
    travel_available: bool


class _History(NamedTuple):
    day: int
    recent: int | None
    previous: int | None


_GAME_CITY_COLUMNS = ("Season", "DayNum", "WTeamID", "LTeamID", "CRType", "CityID")


def load_game_cities(source, league):
    """Return unique game-city assignments from an extracted directory or ZIP."""
    if league not in LEAGUES:
        raise ValueError("league must be M or W")
    path = Path(source)
    stem = f"{league}GameCities"
    member = stem + ".csv"
    with (ZipFile(path) if path.is_file() else nullcontext(path)) as root:
        present = member in root.namelist() if isinstance(root, ZipFile) else (root / member).is_file()
        return _city_assignments(root, stem) if present else {}


def _city_assignments(root, stem):
    known = {_int(row, "CityID", 1) for row in _rows(root, "Cities", ("CityID", "City", "State"))}
    cities = {}
    for row in _rows(root, stem, _GAME_CITY_COLUMNS):
        first, second = sorted((_int(row, "WTeamID", 1), _int(row, "LTeamID", 1)))
        key = (_int(row, "Season", 1), _int(row, "DayNum"), first, second)
        city = _int(row, "CityID") if row["CityID"].strip() else None
        city = city if city in known else None
        if cities.setdefault(key, city) != city:
            cities[key] = None
    return {key: city for key, city in cities.items() if city is not None}


def _differential(day, a, b):
    if a is None or b is None:
        return ScheduleFeature(0, 0, False, False)
    rest = min(7, day - a.day) - min(7, day - b.day)
    if None in (a.recent, a.previous, b.recent, b.previous):
        return ScheduleFeature(rest, 0, True, False)
    travel = (a.recent != a.previous) - (b.recent != b.previous)
    return ScheduleFeature(rest, travel, True, True)


def _season_features(days, cities, features):
    history = {}
    for day, slate in groupby(days, key=lambda game: game.day):
        venues = {}
        repeated = set()
        for game in slate:
            features[game.key] = _differential(day, history.get(game.team_a), history.get(game.team_b))
            for team in (game.team_a, game.team_b):
                if team in venues:
                    repeated.add(team)
                venues[team] = cities.get(game.key)
        for team, city in venues.items():
            old = history.get(team)
            recent, previous = (None, None) if team in repeated else (city, old.recent if old else None)
            history[team] = _History(day, recent, previous)


def schedule_features(games, cities):
    """Return A-minus-B features using only previous days within each season.

    A team with multiple games on one day has an unknown order of venues.
    Such days contribute rest history and withhold ambiguous city history.
    """
    ordered = _ordered(games)
    features = {}
    for _, season in groupby(ordered, key=lambda game: game.season):
        _season_features(season, cities, features)
    return features

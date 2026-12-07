"""Read locally supplied March Machine Learning Mania archive CSVs.

Pass a ZIP or extracted CSV directory to load_archive() and choose league M or W.
Archive.games is sorted
by season, day and unordered team IDs. Game attributes and box scores are
oriented to A/B, with margin in A-minus-B points and A's location H, A or N.
Box scores and margins describe completed games. Consumers must use only
strictly earlier games when deriving pregame form.

RankIndex.pair_before(game, system) returns both ranks from the most recent
shared ranking day strictly before the game day in that season, or None.
This uses the archive's day numbers as given and implies no publication
clock or revision history. RankIndex.coverage(games) counts paired and
missing games for every archived system on the supplied game cohort.
tests/test_ncaa_archive.py builds synthetic CSVs with the expected headers.
"""

from array import array
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable
from contextlib import nullcontext
import csv
from dataclasses import dataclass
from hashlib import sha256
from io import TextIOWrapper
from pathlib import Path
from typing import NamedTuple
from zipfile import ZipFile


class BoxScore(NamedTuple):
    fgm: int
    fga: int
    fgm3: int
    fga3: int
    ftm: int
    fta: int
    offensive_rebounds: int
    defensive_rebounds: int
    assists: int
    turnovers: int
    steals: int
    blocks: int
    personal_fouls: int


@dataclass(frozen=True, slots=True)
class Game:
    season: int
    day_num: int
    phase: str
    a_team_id: int
    b_team_id: int
    a_score: int
    b_score: int
    a_location: str
    num_ot: int
    a_stats: BoxScore
    b_stats: BoxScore

    @property
    def margin(self) -> int:
        return self.a_score - self.b_score


class RankPair(NamedTuple):
    day_num: int
    a_rank: int
    b_rank: int


class RankCoverage(NamedTuple):
    total: int
    paired: int
    missing: int


class RankIndex:
    """One sorted day array and one parallel ordinal array per team and system."""

    def __init__(self, series: dict[tuple[int, int], dict[str, tuple[array, array]]]):
        self._series = series
        self.systems = tuple(sorted({system for group in series.values() for system in group}))

    def systems_in(self, seasons: Iterable[int]) -> tuple[str, ...]:
        scope = frozenset(seasons)
        return tuple(sorted({system for (season, _), group in self._series.items()
                             if season in scope for system in group}))

    def latest_before(
        self, season: int, team_id: int, system: str, day_num: int
    ) -> tuple[int, int] | None:
        """Return the latest individual (ranking day, ordinal) strictly before day_num."""
        series = self._series.get((season, team_id), {}).get(system)
        if series is None:
            return None
        days, ranks = series
        index = bisect_left(days, day_num) - 1
        return (days[index], ranks[index]) if index >= 0 else None

    def _team_series(self, game: Game):
        return (
            self._series.get((game.season, game.a_team_id), {}),
            self._series.get((game.season, game.b_team_id), {}),
        )

    def pair_before(self, game: Game, system: str) -> RankPair | None:
        a, b = self._team_series(game)
        if system in a and system in b:
            return _shared_rank(a[system], b[system], game.day_num)
        return None

    def coverage(self, games: Iterable[Game]) -> dict[str, RankCoverage]:
        total = 0
        paired = Counter()
        for game in games:
            total += 1
            a, b = self._team_series(game)
            for system in a.keys() & b.keys():
                if _shared_rank(a[system], b[system], game.day_num) is not None:
                    paired[system] += 1
        return {
            system: RankCoverage(total, paired[system], total - paired[system])
            for system in self.systems
        }


def _shared_rank(a, b, cutoff: int) -> RankPair | None:
    a_days, a_ranks = a
    b_days, b_ranks = b
    i = bisect_left(a_days, cutoff) - 1
    j = bisect_left(b_days, cutoff) - 1
    while i >= 0 and j >= 0:
        if a_days[i] == b_days[j]:
            return RankPair(a_days[i], a_ranks[i], b_ranks[j])
        if a_days[i] > b_days[j]:
            i = bisect_right(a_days, b_days[j], 0, i) - 1
        else:
            j = bisect_right(b_days, a_days[i], 0, j) - 1
    return None


@dataclass(frozen=True, slots=True)
class Archive:
    teams: dict[int, str]
    games: tuple[Game, ...]
    ranks: RankIndex
    league: str = "M"


LEAGUES = ("M", "W")
_RESULT_STEMS = (("RegularSeasonDetailedResults", "regular"),
                 ("NCAATourneyDetailedResults", "tournament"))
_RANK_STEM = "MMasseyOrdinals"


def input_files(league: str) -> tuple[str, ...]:
    if league not in LEAGUES:
        raise ValueError("league must be M or W")
    stems = ("Teams", *(stem for stem, _ in _RESULT_STEMS))
    results = tuple(f"{league}{stem}.csv" for stem in stems)
    return (*results, f"{_RANK_STEM}.csv") if league == "M" else results


_BOX_COLUMNS = "FGM FGA FGM3 FGA3 FTM FTA OR DR Ast TO Stl Blk PF".split()
_WINNER_BOX = tuple("W" + stat for stat in _BOX_COLUMNS)
_LOSER_BOX = tuple("L" + stat for stat in _BOX_COLUMNS)
_RESULT_COLUMNS = (
    "Season", "DayNum", "WTeamID", "WScore", "LTeamID", "LScore", "WLoc", "NumOT",
    *_WINNER_BOX, *_LOSER_BOX,
)
_RANK_COLUMNS = ("Season", "RankingDayNum", "SystemName", "TeamID", "OrdinalRank")
_REVERSE_LOCATION = {"H": "A", "A": "H", "N": "N"}


class _CsvRow(dict):
    def __init__(self, values, source, line):
        super().__init__(values)
        self.location = f"{source}:{line}"

    def error(self, message):
        return ValueError(f"{self.location}: {message}")


def _open_csv(root, name):
    if isinstance(root, ZipFile):
        if sum(member.filename == name for member in root.infolist()) != 1:
            raise ValueError(f"{name}: expected one archive member")
        return TextIOWrapper(root.open(name), encoding="utf-8-sig", newline="")
    return (root / name).open(newline="", encoding="utf-8-sig")


def _rows(root, name: str, columns: tuple[str, ...]):
    filename = name + ".csv"
    with _open_csv(root, filename) as file:
        reader = csv.DictReader(file, strict=True)
        try:
            header = reader.fieldnames or []
            missing = set(columns) - set(header)
            if missing or len(header) != len(set(header)) or not all(col.strip() for col in header):
                raise ValueError(f"{filename}:1: invalid header, missing columns {sorted(missing)}")
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError(f"{filename}:{reader.line_num}: row does not match header")
                yield _CsvRow(row, filename, reader.line_num)
        except (csv.Error, UnicodeError):
            line = max(1, reader.reader.line_num, reader.line_num)
            raise ValueError(f"{filename}:{line}: malformed CSV") from None


def _int(row, column: str, minimum: int = 0) -> int:
    try:
        value = int(row[column])
    except ValueError:
        raise row.error(f"invalid {column}") from None
    if not minimum <= value <= 0xFFFFFFFF:
        raise row.error(f"invalid {column}")
    return value


def _team_id(row, column, teams) -> int:
    team_id = _int(row, column, 1)
    if team_id not in teams:
        raise row.error(f"unknown TeamID in {column}")
    return team_id


def _load_teams(root: Path | ZipFile, league: str) -> dict[int, str]:
    teams = {}
    for row in _rows(root, f"{league}Teams", ("TeamID", "TeamName")):
        team_id = _int(row, "TeamID", 1)
        name = row["TeamName"].strip()
        if not name or teams.setdefault(team_id, name) != name:
            raise row.error("invalid or conflicting TeamName")
    return teams


def _load_games(root: Path | ZipFile, teams: dict[int, str], league: str) -> tuple[Game, ...]:
    games = {}
    for stem, phase in _RESULT_STEMS:
        for row in _rows(root, league + stem, _RESULT_COLUMNS):
            season = _int(row, "Season", 1)
            day = _int(row, "DayNum")
            winner = _team_id(row, "WTeamID", teams)
            loser = _team_id(row, "LTeamID", teams)
            w_score, l_score = _int(row, "WScore"), _int(row, "LScore")
            w_loc = row["WLoc"]
            if winner == loser or w_score <= l_score or w_loc not in _REVERSE_LOCATION:
                raise row.error("invalid game identity, score, or WLoc")
            low, high = sorted((winner, loser))
            key = season, day, low, high
            # Only game identity enters the orientation, so swapping the result
            # or changing the venue cannot change which team is A.
            bit = sha256(f"{season}/{day}/{low}/{high}".encode("ascii")).digest()[0] & 1
            a_team = (low, high)[bit]
            w_stats = BoxScore(*(_int(row, column) for column in _WINNER_BOX))
            l_stats = BoxScore(*(_int(row, column) for column in _LOSER_BOX))
            num_ot = _int(row, "NumOT")
            if a_team == winner:
                game = Game(season, day, phase, winner, loser, w_score, l_score, w_loc,
                            num_ot, w_stats, l_stats)
            else:
                game = Game(season, day, phase, loser, winner, l_score, w_score,
                            _REVERSE_LOCATION[w_loc], num_ot, l_stats, w_stats)
            if games.setdefault(key, game) != game:
                raise row.error("conflicting game")
    return tuple(games[key] for key in sorted(games))


def _load_ranks(root: Path | ZipFile, teams: dict[int, str]) -> RankIndex:
    by_series = {}
    for row in _rows(root, _RANK_STEM, _RANK_COLUMNS):
        season = _int(row, "Season", 1)
        team = _team_id(row, "TeamID", teams)
        system = row["SystemName"].strip()
        day = _int(row, "RankingDayNum")
        rank = _int(row, "OrdinalRank", 1)
        if not system:
            raise row.error("missing SystemName")
        key = season, team, system
        days = by_series.setdefault(key, {})
        if days.setdefault(day, rank) != rank:
            raise row.error("conflicting rank for system, team, and ranking day")

    series = {}
    while by_series:
        (season, team, system), days = by_series.popitem()
        ordered = sorted(days)
        series.setdefault((season, team), {})[system] = (
            array("I", ordered), array("I", (days[day] for day in ordered)),
        )
    return RankIndex(series)


def load_archive(directory: str | Path, *, league: str = "M") -> Archive:
    """Load league results; the official archive includes ranks only for men."""
    if league not in LEAGUES:
        raise ValueError("league must be M or W")
    path = Path(directory)
    with (ZipFile(path) if path.is_file() else nullcontext(path)) as root:
        teams = _load_teams(root, league)
        games = _load_games(root, teams, league)
        ranks = _load_ranks(root, teams) if league == "M" else RankIndex({})
        return Archive(teams, games, ranks, league)

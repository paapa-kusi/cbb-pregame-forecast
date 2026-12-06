"""Day-ordered NCAA margin forecasts from normalized completed games.

Season is a year label and day is its nonnegative ordinal (gaps are fine).
All margins are in points from the lower team ID's perspective. The information
cutoff is the start of each (season, day); earlier-day finals are assumed known.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from itertools import groupby, product
from math import isfinite
from typing import Iterable, Iterator

from market_eval import EFF_LAMBDA_GRID, ELO_CARRY_GRID, ELO_K_GRID


GameKey = tuple[int, int, int, int]


def _finite_number(value):
    return type(value) in (int, float) and isfinite(value)


@dataclass(frozen=True)
class Game:
    season: int
    day: int
    team_a: int
    team_b: int
    a_home: int
    score_a: int
    score_b: int
    possessions_a: float | None
    possessions_b: float | None

    def __post_init__(self):
        for name in ("season", "day", "team_a", "team_b", "score_a", "score_b"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
        if self.team_a >= self.team_b:
            raise ValueError("team_a must be the lower team ID")
        if type(self.a_home) is not int or self.a_home not in (-1, 0, 1):
            raise ValueError("a_home must be -1 (away), 0 (neutral), or 1 (home)")
        for name in ("possessions_a", "possessions_b"):
            value = getattr(self, name)
            if value is not None and (not _finite_number(value) or value <= 0):
                raise ValueError(f"{name} must be positive and finite")

    @property
    def key(self) -> GameKey:
        return (self.season, self.day, self.team_a, self.team_b)

    @property
    def margin(self) -> int:
        return self.score_a - self.score_b


@dataclass(frozen=True)
class Parameters:
    elo_k: float
    elo_carry: float
    ridge: float
    site_edge: float | None = None

    def __post_init__(self):
        if not _finite_number(self.elo_k) or not 0 < self.elo_k <= 1:
            raise ValueError("elo_k must be in (0, 1]")
        if not _finite_number(self.elo_carry) or not 0 <= self.elo_carry <= 1:
            raise ValueError("elo_carry must be in [0, 1]")
        if not _finite_number(self.ridge) or self.ridge <= 0:
            raise ValueError("ridge must be positive and finite")
        if self.site_edge is not None and not _finite_number(self.site_edge):
            raise ValueError("site_edge must be finite")


@dataclass(frozen=True)
class Prediction:
    zero: float
    site_edge: float
    elo: float
    efficiency: float


@dataclass(frozen=True)
class _Day:
    season: int
    games: tuple[Game, ...]
    home_edge: float


def _ordered(games):
    ordered = sorted(games, key=lambda game: game.key)
    for left, right in zip(ordered, ordered[1:]):
        if left.key == right.key:
            raise ValueError(f"duplicate normalized game: {left.key}")
    return ordered


def _days(ordered):
    home_margin = home_games = 0
    days = []
    for (season, _), rows in groupby(ordered, key=lambda game: (game.season, game.day)):
        batch = tuple(rows)
        edge = home_margin / home_games if home_games else 0.0
        days.append(_Day(season, batch, edge))
        for game in batch:
            home_margin += game.a_home * game.margin
            home_games += abs(game.a_home)
    return days


def _elo_margins(days, k, carry) -> Iterator[float]:
    # Shrink toward zero once per elapsed season, on each team's next appearance.
    ratings = {}
    for day in days:
        entering = {}
        for game in day.games:
            for team in (game.team_a, game.team_b):
                if team not in entering:
                    rating, last = ratings.get(team, (0.0, day.season))
                    entering[team] = rating * carry ** (day.season - last)

        changes = defaultdict(float)
        for game in day.games:
            margin = entering[game.team_a] - entering[game.team_b] + game.a_home * day.home_edge
            yield margin
            delta = k * (game.margin - margin)
            changes[game.team_a] += delta
            changes[game.team_b] -= delta

        for team, rating in entering.items():
            ratings[team] = (rating + changes[team], day.season)


@dataclass
class _Team:
    opponents: dict[int, int] = field(default_factory=dict)
    games: int = 0
    scored: float = 0.0
    allowed: float = 0.0
    pace: float = 0.0
    offense: float = 0.0
    defense: float = 0.0
    tempo: float = 0.0

    def add(self, opponent, scored, allowed, pace):
        self.opponents[opponent] = self.opponents.get(opponent, 0) + 1
        self.games += 1
        self.scored += scored
        self.allowed += allowed
        self.pace += pace


class _EfficiencyState:
    """Current-season sufficient statistics for additive ridge ratings.

    Defense is points allowed per 100 possessions above the league mean.
    Pace is the mean of both teams' possession counts in a game.
    """

    def __init__(self):
        self.teams = defaultdict(_Team)
        self.order = []
        self.games = 0
        self.rate_sum = self.pace_sum = self.mean_pace = 0.0

    def observe(self, game, home_edge):
        if game.possessions_a is None or game.possessions_b is None:
            return
        venue = game.a_home * home_edge / 2
        rate_a = 100 * (game.score_a - venue) / game.possessions_a
        rate_b = 100 * (game.score_b + venue) / game.possessions_b
        pace = (game.possessions_a + game.possessions_b) / 2
        for team, opponent, scored, allowed in (
            (game.team_a, game.team_b, rate_a, rate_b),
            (game.team_b, game.team_a, rate_b, rate_a),
        ):
            if team not in self.teams:
                self.order.append(team)
            self.teams[team].add(opponent, scored, allowed, pace)
        self.games += 1
        self.rate_sum += rate_a + rate_b
        self.pace_sum += pace

    def solve(self, ridge):
        if not self.games:
            return
        mean_rate = self.rate_sum / (2 * self.games)
        self.mean_pace = self.pace_sum / self.games
        # Warm-start coordinate descent. Sufficient statistics replace individual
        # games with weighted opponent edges. The sweep cap bounds daily work.
        for _ in range(25):
            max_change = 0.0
            for team in self.order:
                row = self.teams[team]
                against_defense = against_offense = against_tempo = 0.0
                for opponent, count in row.opponents.items():
                    other = self.teams[opponent]
                    against_defense += count * other.defense
                    against_offense += count * other.offense
                    against_tempo += count * other.tempo

                denom = row.games + ridge
                rate_center = row.games * mean_rate
                offense = (row.scored - rate_center - against_defense) / denom
                defense = (row.allowed - rate_center - against_offense) / denom
                tempo = (row.pace - row.games * self.mean_pace - against_tempo) / denom
                max_change = max(max_change, abs(offense - row.offense),
                                 abs(defense - row.defense), abs(tempo - row.tempo))
                row.offense, row.defense, row.tempo = offense, defense, tempo
            if max_change < 1e-8:
                break

    def margin(self, game):
        unseen = _Team()
        a = self.teams.get(game.team_a, unseen)
        b = self.teams.get(game.team_b, unseen)
        pace = max(0.0, self.mean_pace + a.tempo + b.tempo)
        return ((a.offense + b.defense) - (b.offense + a.defense)) * pace / 100


def _efficiency_margins(days, ridge) -> Iterator[float]:
    for _, season_days in groupby(days, key=lambda day: day.season):
        state = _EfficiencyState()
        for day in season_days:
            state.solve(ridge)
            for game in day.games:
                yield state.margin(game) + game.a_home * day.home_edge
            for game in day.games:
                state.observe(game, day.home_edge)


def _fit(ordered) -> Parameters:
    if not ordered:
        raise ValueError("training requires at least one completed game")
    days = _days(ordered)
    margins = [game.margin for game in ordered]

    def absolute_error_sum(predictions):
        return sum(abs(actual - pred) for actual, pred in zip(margins, predictions, strict=True))

    # Every candidate gets the same training games and chronological cutoffs,
    # so minimizing total absolute error also minimizes training MAE.
    k, carry = min(product(ELO_K_GRID, ELO_CARRY_GRID),
                   key=lambda pair: absolute_error_sum(_elo_margins(days, *pair)))
    ridge = min(EFF_LAMBDA_GRID,
                key=lambda value: absolute_error_sum(_efficiency_margins(days, value)))
    hosted = [game.a_home * game.margin for game in ordered if game.a_home]
    site_edge = sum(hosted) / len(hosted) if hosted else 0.0
    return Parameters(k, carry, ridge, site_edge)


def fit(training_games: Iterable[Game]) -> Parameters:
    """Select immutable parameters by prequential MAE on the supplied training games."""
    return _fit(_ordered(training_games))


def _predict(ordered, parameters):
    days = _days(ordered)
    sites = (game.a_home * (day.home_edge if parameters.site_edge is None else parameters.site_edge)
             for day in days for game in day.games)
    elo = _elo_margins(days, parameters.elo_k, parameters.elo_carry)
    efficiency = _efficiency_margins(days, parameters.ridge)
    for game, site, elo_margin, eff_margin in zip(ordered, sites, elo, efficiency, strict=True):
        yield game.key, Prediction(0.0, site, elo_margin, eff_margin)


def predict(games: Iterable[Game], parameters: Parameters) -> dict[GameKey, Prediction]:
    """Replay frozen parameters and return predictions in normalized key order."""
    return dict(_predict(_ordered(games), parameters))


def evaluate(
    games: Iterable[Game], holdout_seasons: Iterable[int],
) -> tuple[Parameters, dict[GameKey, Prediction]]:
    """Tune on preceding seasons and return forecasts for the latest 3–5 observed seasons.

    The site-only forecast uses the fixed training estimate. Earlier holdout
    days update Elo, ridge and their prior-day venue estimate. Ridge ratings
    start fresh each season.
    """
    holdouts = tuple(holdout_seasons)
    if (not 3 <= len(holdouts) <= 5 or any(type(year) is not int for year in holdouts)
            or len(set(holdouts)) != len(holdouts)):
        raise ValueError("declare 3 to 5 distinct holdout season years")
    ordered = _ordered(games)
    seasons = sorted({game.season for game in ordered})
    if sorted(holdouts) != seasons[-len(holdouts):]:
        raise ValueError("holdouts must be the latest observed seasons")
    cutoff = min(holdouts)
    parameters = _fit([game for game in ordered if game.season < cutoff])
    return parameters, {key: row for key, row in _predict(ordered, parameters) if key[0] >= cutoff}

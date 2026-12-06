"""Translate the local NCAA archive into the retrospective model contract."""

from ncaa_archive import BoxScore, Game as ArchiveGame, RankPair
from ncaa_walkforward import Game

_LOCATION = {"H": 1, "N": 0, "A": -1}
HOLDOUT_SEASONS = (2022, 2023, 2024, 2025)


def _possessions(box: BoxScore) -> float | None:
    estimated = box.fga - box.offensive_rebounds + box.turnovers + 0.475 * box.fta
    return estimated if box.fga and estimated > 0 else None


def primary_games(games):
    """Select the frozen primary input without inspecting outcomes or rankings."""
    rows = tuple(game for game in games if game.season <= HOLDOUT_SEASONS[-1])
    if not set(HOLDOUT_SEASONS) <= {game.season for game in rows}:
        raise ValueError("archive does not cover all four primary holdout seasons")
    return rows


def model_game(game: ArchiveGame) -> Game:
    """Use the lower ID's margin, venue, and estimated game possessions."""
    venue = _LOCATION[game.a_location]
    side_a = (game.a_team_id, game.a_score, _possessions(game.a_stats))
    side_b = (game.b_team_id, game.b_score, _possessions(game.b_stats))
    if game.a_team_id > game.b_team_id:
        side_a, side_b = side_b, side_a
        venue = -venue
    team_a, score_a, poss_a = side_a
    team_b, score_b, poss_b = side_b
    return Game(game.season, game.day_num, team_a, team_b, venue, score_a, score_b, poss_a, poss_b)


def rank_gap(game: ArchiveGame, pair: RankPair) -> int:
    """A positive ordinal gap favors the lower team ID, as a positive margin does."""
    if pair.day_num >= game.day_num:
        raise ValueError("ranking day must precede the game day")
    gap = pair.b_rank - pair.a_rank
    return gap if game.a_team_id < game.b_team_id else -gap

"""Retrospective men’s preseason carry experiment. Emits only aggregate metrics."""

import argparse
from collections import defaultdict
from itertools import groupby
import json
from pathlib import Path
from statistics import mean
from zipfile import ZipFile

from ncaa_archive import _rows, load_archive
from ncaa_backtest import (
    _file_digest, _paired_mae, _panel_rows, _score_rows, model_game, primary_games,
)
from ncaa_scorecard import HOLDOUT_SEASONS, fit_scorecard
from ncaa_walkforward import _days, _elo_margins


PANEL = ("DOK", "MAS", "MOR", "PGH", "POM")
TRAIN = range(2013, 2017)
GRID = (0.0, 0.5, 1.0)
DIGEST = "f22cfbdebc4be247fe7182c9d7e831aed85e60f304d77a25afb7bebc53aa7fb3"


def memberships(path):
    result = {}
    with ZipFile(path) as archive:
        for row in _rows(archive, "MTeamConferences", ("Season", "TeamID", "ConfAbbrev")):
            key = int(row["Season"]), int(row["TeamID"])
            conf = row["ConfAbbrev"].strip()
            if not conf or result.setdefault(key, conf) != conf:
                raise ValueError("ambiguous conference membership")
    return result


def centers(ratings, affiliations, year):
    groups = defaultdict(dict)
    for team, (rating, last) in ratings.items():
        conf = affiliations.get((year, team))
        if last == year and conf and conf != "ind":
            groups[conf][team] = rating
    return {team: mean(value for peer, value in group.items() if peer != team)
            for group in groups.values() if len(group) > 1 for team in group}


def margins(days, affiliations, weight):
    ratings = {}
    predictions = {}
    for season, batches in groupby(days, key=lambda day: day.season):
        prior = centers(ratings, affiliations, season - 1)
        for day in batches:
            entering = {}
            changes = defaultdict(float)
            for game in day.games:
                for team in (game.team_a, game.team_b):
                    rating, last = ratings.get(team, (0, season))
                    entering[team] = rating * 0.75 ** (season - last)
                    if last == season - 1:
                        entering[team] += 0.25 * weight * prior.get(team, 0)
                pred = entering[game.team_a] - entering[game.team_b] + game.a_home * day.home_edge
                predictions[game.key] = pred
                delta = 0.1 * (game.margin - pred)
                changes[game.team_a] += delta
                changes[game.team_b] -= delta
            for team, rating in entering.items():
                ratings[team] = rating + changes[team], season
    return predictions


def summarize(rows, models):
    if not rows:
        return {"games": 0}
    mae = {name: mean(abs(row["model_margins"][name] - row["final_margin"]) for row in rows)
           for name in models}
    result = {"games": len(rows), "mae": mae, "candidate_minus_carry": mae["candidate"] - mae["elo"]}
    if "composite" in mae:
        result.update(carry_minus_panel=mae["elo"] - mae["composite"],
                      candidate_minus_panel=mae["candidate"] - mae["composite"])
    return result


def run(path):
    if _file_digest(path) != DIGEST:
        raise ValueError("requires the registered archive digest")
    affiliations = memberships(path)
    archive = load_archive(path)
    pairs = [(src, model_game(src)) for src in primary_games(archive.games)]
    games = [game for _, game in pairs]
    train_days = _days([g for g in games if g.season <= TRAIN[-1]])
    tune = [g for g in games if g.season in TRAIN and g.day < 42]
    grid = {}
    for weight in GRID:
        forecast = margins(train_days, affiliations, weight)
        grid[weight] = mean(abs(g.margin - forecast[g.key]) for g in tune)
    chosen = min(GRID, key=lambda weight: (grid[weight], weight))
    training = (pair for pair in pairs if pair[1].season in TRAIN)
    slopes = fit_scorecard(_score_rows(training, archive.ranks, {}, PANEL), [])["ordinal"]
    if set(slopes) != set(PANEL):
        raise ValueError("missing frozen panel fit")

    days = _days(games)
    elo = dict(zip((g.key for g in games), _elo_margins(days, 0.1, 0.75), strict=True))
    if margins(days, affiliations, 0) != elo:
        raise ValueError("zero weight failed product Elo parity")
    candidate = margins(days, affiliations, chosen)
    held = (pair for pair in pairs if pair[1].season in HOLDOUT_SEASONS and pair[1].day < 42)
    all_early = []
    common = []
    for row in _score_rows(held, archive.ranks, {}, PANEL):
        key = row["game_key"]
        row["model_margins"] = {"elo": elo[key], "candidate": candidate[key]}
        all_early.append(row)
        for matched in _panel_rows([row.copy()], elo, slopes):
            matched["model_margins"]["candidate"] = candidate[key]
            common.append(matched)
    models = ("elo", "candidate", "composite")
    def by_season(rows, names):
        return {year: summarize([r for r in rows if r["season"] == year], names)
                for year in HOLDOUT_SEASONS}
    return {"training_games": len(tune), "training_mae": grid, "weight": chosen,
            "all_early": summarize(all_early, models[:2]), "common": summarize(common, models),
            "all_early_seasons": by_season(all_early, models[:2]),
            "common_seasons": by_season(common, models),
            "paired": _paired_mae(common, ("candidate",)) if common else {},
            "leave_one_season_out": {year: summarize([r for r in common if r["season"] != year], models)
                                     for year in HOLDOUT_SEASONS}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(json.dumps(run(parser.parse_args().archive), indent=2))

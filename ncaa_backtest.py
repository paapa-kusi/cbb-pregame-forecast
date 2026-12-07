"""Translate the local NCAA archive into the retrospective model contract."""

import argparse
from collections import Counter, defaultdict
from itertools import groupby
from math import fsum
from dataclasses import asdict
from hashlib import sha256
import json
from statistics import mean
from pathlib import Path
from zipfile import BadZipFile

from ncaa_archive import LEAGUES, BoxScore, Game as ArchiveGame, RankPair, input_files, load_archive
from ncaa_scorecard import (
    HOLDOUT_SEASONS, _BLOCK_DAYS, _brier_rank, _intervals_of_means, _resample_weeks,
    fit_scorecard, score_seasons,
)
from ncaa_walkforward import Game, _days, _elo_margins, fit, predict

_LOCATION = {"H": 1, "N": 0, "A": -1}
CALIBRATION_START = 2017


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


def _score_rows(pairs, ranks, predictions, systems=None):
    systems = ranks.systems if systems is None else systems
    for source, game in pairs:
        gaps = {}
        for system in systems:
            pair = ranks.pair_before(source, system)
            if pair is not None:
                gaps[system] = rank_gap(source, pair)
        forecast = predictions.get(game.key)
        yield {"season": game.season, "day_num": game.day, "game_key": game.key,
               "final_margin": game.margin,
               "model_margins": asdict(forecast) if forecast else {}, "rank_gaps": gaps}


def retrospective(archive, *, intervals=False):
    """Fit and score the declared retrospective without returning game records."""
    pairs = [(source, model_game(source)) for source in primary_games(archive.games)]
    tune = [(row, game) for row, game in pairs if game.season < CALIBRATION_START]
    calibration = [(row, game) for row, game in pairs
                   if CALIBRATION_START <= game.season < HOLDOUT_SEASONS[0]]
    held = [(row, game) for row, game in pairs if game.season in HOLDOUT_SEASONS]
    if not tune or not calibration:
        raise ValueError("archive does not cover the tuning and calibration blocks")
    parameters = fit(game for _, game in tune)
    predictions = predict((game for _, game in pairs), parameters)
    fitted = fit_scorecard(_score_rows(tune, archive.ranks, {}),
                          _score_rows(calibration, archive.ranks, predictions))
    report = score_seasons(_score_rows(held, archive.ranks, predictions), fitted,
                           systems=archive.ranks.systems_in(HOLDOUT_SEASONS),
                           models=("zero", "site_edge", "elo", "efficiency"), intervals=intervals)
    report.update(
        scope="retrospective_day_ordered_archive",
        frozen_parameters=asdict(parameters),
        tune_games=len(tune),
        calibration_games=len(calibration),
        phases=dict(Counter(source.phase for source, _ in held)),
        holdout_games_without_both_possession_estimates=sum(
            game.possessions_a is None or game.possessions_b is None for _, game in held),
        ordinal_archive_inventory=list(archive.ranks.systems),
        tuning_games_by_season=dict(Counter(game.season for _, game in tune)),
        calibration_games_by_season=dict(Counter(game.season for _, game in calibration)),
        closing_benchmark_source=None,
    )
    if archive.league == "W":
        report.update(league="W", ordinal_status="not_in_competition_archive")
    return report


def _panel_coverage(games, ranks):
    years = range(2013, HOLDOUT_SEASONS[-1] + 1)
    groups = {year: tuple(rows) for year, rows in groupby(games, key=lambda game: game.season)}
    if any(year not in groups for year in years):
        raise ValueError("ordinal panel requires every declared season")
    inventory = ranks.systems_in(years)
    coverage = {year: ranks.coverage(groups[year]) for year in years}
    coverage = {year: {name: counts[name] for name in inventory} for year, counts in coverage.items()}
    names = [name for name in inventory if all(
        10 * coverage[year][name].paired >= 9 * coverage[year][name].total for year in years)]
    return coverage, names


def _panel_rows(rows, elo, slopes):
    for row in rows:
        gaps = row["rank_gaps"]
        if len(gaps) != len(slopes):
            continue
        margins = {name: gaps[name] * slopes[name]["slope"] for name in slopes}
        row["model_margins"] = {"elo": elo[row["game_key"]], "composite": mean(margins.values()),
                                **{f"system:{name}": margin for name, margin in margins.items()}}
        row["rank_gaps"] = {}
        yield row


def ordinal_panel(archive):
    if archive.league != "M":
        raise ValueError("ordinal panel requires the men's archive")
    games = primary_games(archive.games)
    coverage, names = _panel_coverage(games, archive.ranks)
    report = {"scope": "ordinal_panel_adr", "systems": names, "matched": {},
              "coverage": {year: {name: counts._asdict() for name, counts in rows.items()}
                           for year, rows in coverage.items()}}
    if len(names) < 5:
        return dict(report, withheld="fewer_than_five_systems")
    return _fit_panel(games, archive.ranks, names, report)


def _fit_panel(games, ranks, names, report):
    pairs = [(source, model_game(source)) for source in games]
    elo = dict(zip((game.key for _, game in pairs),
                   _elo_margins(_days([game for _, game in pairs]), 0.1, 0.75), strict=True))
    rows = list(_score_rows((pair for pair in pairs if pair[1].season >= 2013), ranks, {}, names))
    slopes = fit_scorecard((row for row in rows if row["season"] < CALIBRATION_START), [])["ordinal"]
    if sorted(slopes) != names:
        return dict(report, withheld="missing_margin_fit")
    calibrate = _panel_rows((row for row in rows if CALIBRATION_START <= row["season"] <= 2021), elo, slopes)
    holdout = list(_panel_rows((row for row in rows if row["season"] in HOLDOUT_SEASONS), elo, slopes))
    return _score_panel(report, calibrate, holdout)


def _score_panel(report, calibrate, holdout):
    matched = Counter(row["season"] for row in holdout)
    report["matched"] = {year: matched[year] for year in HOLDOUT_SEASONS}
    if any(matched[year] < max(100, (next(iter(report["coverage"][year].values()))["total"] + 1) // 2)
           for year in HOLDOUT_SEASONS):
        return dict(report, withheld="insufficient_common_games")
    fitted = fit_scorecard([], calibrate)
    if set(fitted["calibration"]["models"]) != set(holdout[0]["model_margins"]):
        return dict(report, withheld="missing_calibration")
    scores = score_seasons(holdout, fitted, intervals=True)
    pooled = scores["models"]["pooled"]
    return dict(report, models=scores["models"], interval_method=scores["interval_method"],
                brier_rank=_brier_rank(pooled), paired_mae=_paired_mae(holdout, pooled))


def _paired_mae(holdout, models):
    weeks = defaultdict(list)
    for row in holdout:
        weeks[row["season"], row["day_num"] // _BLOCK_DAYS].append(row)
    strata = Counter(year for year, _ in weeks)
    draws = _resample_weeks(tuple(strata[year] for year in sorted(strata)))
    blocks = [weeks[key] for key in sorted(weeks)]
    counts = list(map(len, blocks))
    return {name: _model_mae_gap(name, blocks, draws, counts) for name in models if name != "elo"}


def _model_mae_gap(name, blocks, draws, counts):
    sums = [fsum(abs(row["model_margins"][name] - row["final_margin"])
                 - abs(row["model_margins"]["elo"] - row["final_margin"]) for row in block)
            for block in blocks]
    n = sum(counts)
    return {"n": n, "mae_minus_elo": fsum(sums) / n,
            "ci_95": _intervals_of_means(draws, counts, sums)[0]}


def _file_digest(path):
    checksum = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="local official ZIP or extracted CSV directory")
    parser.add_argument("--league", choices=LEAGUES, default="M", help="M for men (default), W for women")
    parser.add_argument("--intervals", action="store_true", help="include 95% calendar-block confidence intervals")
    parser.add_argument("--ordinal-panel", action="store_true", help="run the preregistered men's ordinal panel")
    args = parser.parse_args()
    try:
        source = args.archive
        files = ({name: source / name for name in input_files(args.league)}
                 if source.is_dir() else {"zip": source})
        manifest = {name: _file_digest(path) for name, path in files.items()}
        archive = load_archive(source, league=args.league)
        report = ordinal_panel(archive) if args.ordinal_panel else retrospective(archive, intervals=args.intervals)
        if any(_file_digest(path) != manifest[name] for name, path in files.items()):
            raise ValueError("archive changed during evaluation")
        report["source"] = {"competition": "march-machine-learning-mania-2026",
                            "sha256": manifest}
        print(json.dumps(report, sort_keys=True, allow_nan=False))
    except (OSError, BadZipFile, ValueError):
        parser.exit(1, "Retrospective evaluation stopped. Check the local official archive and its coverage.\n")


if __name__ == "__main__":
    main()

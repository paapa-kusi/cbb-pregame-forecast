"""Run the preregistered NCAA margin ablations and emit aggregate JSON."""

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import chain
import json
from math import fsum
from pathlib import Path
import sys
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ncaa_archive import LEAGUES, _load_games, _load_teams
from ncaa_backtest import CALIBRATION_START, _file_digest, model_game, primary_games
from ncaa_scorecard import HOLDOUT_SEASONS, _BLOCK_DAYS, _interval_metadata, _intervals_of_means, _resample_weeks
from ncaa_walkforward import Parameters, _days, _efficiency_margins, _elo_margins, _ordered

FROZEN = {"M": Parameters(.1, .75, 5), "W": Parameters(.1, 1, 5)}


class _MarginUpdate(NamedTuple):
    team_a: int
    team_b: int
    a_home: int
    margin: int


def _capped(days, cap):
    """Clip only the update target. Keep each day's previously known venue edge."""
    for day in days:
        games = tuple(_MarginUpdate(g.team_a, g.team_b, g.a_home, max(-cap, min(cap, g.margin)))
                      for g in day.games)
        yield replace(day, games=games)


def _choose(training, candidates):
    """Select by prequential training MAE. Preserve registered candidate order on ties."""
    trials = []
    best = None
    for setting, margins in candidates:
        mae = fsum(abs(margins[index] - actual) for index, actual in training) / len(training)
        trials.append({"setting": setting, "mae": mae})
        if best is None or mae < best[0]:
            best = mae, setting, margins
    return best[1], best[2], trials


class _Comparison:
    def __init__(self, games):
        self.training = [(i, g.margin) for i, g in enumerate(games) if g.season < CALIBRATION_START]
        weeks = defaultdict(list)
        for i, game in enumerate(games):
            if game.season in HOLDOUT_SEASONS:
                weeks[game.season, game.day // _BLOCK_DAYS].append((i, game.margin))
        week_keys = sorted(weeks)
        strata = Counter(year for year, _ in week_keys)
        if not self.training or set(strata) != set(HOLDOUT_SEASONS):
            raise ValueError("ablation requires training and all declared holdout seasons")
        self.years = [year for year, _ in week_keys]
        self.blocks = [weeks[key] for key in week_keys]
        self.counts = list(map(len, self.blocks))
        self.draws = _resample_weeks(tuple(strata[year] for year in HOLDOUT_SEASONS))

    def report(self, selected, control, trials=None):
        setting, margins = selected
        errors = [fsum(abs(margins[i] - actual) for i, actual in block) for block in self.blocks]
        control_errors = [fsum(abs(control[i] - actual) for i, actual in block) for block in self.blocks]
        deltas = [fsum(abs(margins[i] - actual) - abs(control[i] - actual) for i, actual in block)
                  for block in self.blocks]
        ci, = _intervals_of_means(self.draws, self.counts, deltas)
        n = sum(self.counts)
        change = fsum(deltas) / n
        seasons = self._by_season(errors, control_errors, deltas)
        keep = (change <= -.05 and ci is not None and ci[1] < 0
                and sum(row["mae_change"] < 0 for row in seasons.values()) >= 3)
        return {"setting": setting, "n": n, "mae": fsum(errors) / n,
                "control_mae": fsum(control_errors) / n, "mae_change": change, "paired_ci_95": ci,
                "seasons": seasons, "training_grid": trials, "retain_for_validation": keep}

    def _by_season(self, errors, controls, deltas):
        indices = defaultdict(list)
        for i, year in enumerate(self.years):
            indices[year].append(i)
        seasons = {}
        for year, rows in indices.items():
            n = sum(self.counts[i] for i in rows)
            seasons[year] = {"n": n, "mae": fsum(errors[i] for i in rows) / n,
                             "control_mae": fsum(controls[i] for i in rows) / n,
                             "mae_change": fsum(deltas[i] for i in rows) / n}
        return seasons


def _run_family(comparison, control, candidates):
    setting, margins, trials = _choose(comparison.training, candidates)
    return comparison.report((setting, margins), control, trials), (setting, margins)


def _blend(days, games, base, ridge):
    # Efficiency resets at each season boundary. Keep the day venue edge that
    # was computed from the full chronology, including the unscored years.
    scored = [day for day in days if day.season < CALIBRATION_START or day.season in HOLDOUT_SEASONS]
    efficiency = dict(zip((game.key for game in chain.from_iterable(day.games for day in scored)),
                          _efficiency_margins(scored, ridge), strict=True))
    for weight in (0, .25, .5, .75, 1):
        yield weight, [(1 - weight) * margin + weight * efficiency.get(game.key, margin)
                       for game, margin in zip(games, base, strict=True)]


def _schedule(comparison, games, base, features):
    features = tuple(features[game.key] for game in games)
    rest_trials = ((weight, [margin + weight * row.rest for margin, row in zip(base, features, strict=True)])
                   for weight in (0, .25, .5))
    rest, (_, rest_margins) = _run_family(comparison, base, rest_trials)
    travel_trials = ((weight, [margin + weight * row.travel
                               for margin, row in zip(rest_margins, features, strict=True)])
                     for weight in (0, -.5, -1))
    travel, (weight, margins) = _run_family(comparison, rest_margins, travel_trials)
    joint = comparison.report(({"rest": rest["setting"], "travel": weight}, margins), base)
    availability = {}
    for season in HOLDOUT_SEASONS:
        rows = [feature for game, feature in zip(games, features, strict=True) if game.season == season]
        availability[season] = {"n": len(rows), "rest": sum(row.rest_available for row in rows),
                                "travel": sum(row.travel_available for row in rows)}
    return {"rest_only_vs_elo": rest, "travel_added_vs_rest_only": travel,
            "rest_and_travel_vs_elo": joint, "availability": availability}


def run_ablation(games, league, features):
    games = _ordered(games)
    parameters = FROZEN[league]
    days = _days(games)
    comparison = _Comparison(games)
    k, carry, ridge = parameters.elo_k, parameters.elo_carry, parameters.ridge
    base = list(_elo_margins(days, k, carry))
    blend, _ = _run_family(comparison, base, _blend(days, games, base, ridge))
    caps = ((limit, list(_elo_margins(_capped(days, limit), k, carry))) for limit in (15, 25, 35))
    capped, _ = _run_family(comparison, base, chain([(None, base)], caps))
    no_carry = base if carry == 1 else list(_elo_margins(days, k, 1))
    carries = ((setting, base if setting == carry else list(_elo_margins(days, k, setting)))
               for setting in (.5, .75))
    regression, _ = _run_family(comparison, no_carry, chain([(1, no_carry)], carries))
    return {"league": league, "baseline": {"elo_k": k, "elo_carry": carry, "ridge": ridge},
            "blend_vs_elo": blend, "cap_vs_elo": capped, "carry_vs_no_shrinkage": regression,
            "published_carry_vs_no_shrinkage": comparison.report((carry, base), no_carry),
            **_schedule(comparison, games, base, features), **_interval_metadata(True)}


def main():
    from benchmarks.ncaa_schedule import load_game_cities, schedule_features

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="path to the approved local competition ZIP")
    parser.add_argument("--league", required=True, choices=LEAGUES)
    args = parser.parse_args()
    try:
        source_sha = _file_digest(args.archive)
        with ZipFile(args.archive) as archive:
            teams = _load_teams(archive, args.league)
            games = list(map(model_game, primary_games(_load_games(archive, teams, args.league))))
        cities = load_game_cities(args.archive, args.league)
        report = run_ablation(games, args.league, schedule_features(games, cities))
        if _file_digest(args.archive) != source_sha:
            raise ValueError("archive changed during evaluation")
        report["source_sha256"] = source_sha
        print(json.dumps(report, sort_keys=True, allow_nan=False))
    except (OSError, ValueError, KeyError, BadZipFile) as error:
        parser.exit(1, f"Ablation stopped ({type(error).__name__}). Check the archive and coverage.\n")


if __name__ == "__main__":
    main()

"""Decompose the women-minus-men Elo-over-efficiency MAE advantage by pregame mismatch type.

Research prototype for docs/research/womens-elo-gap.md. It replays the frozen
published settings, assigns every game a pregame mismatch type from fixed
training-derived bins, and splits the league gap in mean paired advantage
(|efficiency error| - |Elo error|) into a composition term and a within-type
term with the symmetric Kitagawa standardization. Association only.
The script prints aggregate JSON and never emits game rows.
"""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import json
from math import fsum
from pathlib import Path
from random import Random
import sys
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ncaa_archive import _load_games, _load_teams
from ncaa_backtest import CALIBRATION_START, _file_digest, model_game, primary_games
from ncaa_scorecard import HOLDOUT_SEASONS, _BLOCK_DAYS
from ncaa_walkforward import Parameters, _days, _efficiency_margins, _elo_margins, _ordered

# Registered before any holdout outcome was read (see the research note).
FROZEN = {"M": Parameters(.1, .75, 5), "W": Parameters(.1, 1, 5)}
PUBLISHED = {"M": {"n": 22463, "elo_mae": 9.346, "efficiency_mae": 9.624},
             "W": {"n": 21560, "elo_mae": 9.995, "efficiency_mae": 10.871}}
SEXTILES = tuple(i / 6 for i in range(1, 6))
DECILES = tuple(i / 10 for i in range(1, 10))
VENUES = ("neutral", "favorite_home", "favorite_away")
MIN_TYPE_GAMES = 100
DRAWS = 2000
SEED = 20261208


class Record(NamedTuple):
    season: int
    day: int
    a_home: int
    elo_gap: float      # pregame Elo rating gap, venue term removed
    eff_gap: float      # pregame efficiency rating gap, venue term removed
    elo_error: float    # |Elo forecast - final margin|
    eff_error: float    # |efficiency forecast - final margin|

    @property
    def advantage(self) -> float:
        """Positive when Elo is closer to the final margin than efficiency."""
        return self.eff_error - self.elo_error

    @property
    def week(self):
        return self.season, self.day // _BLOCK_DAYS


def league_records(games, parameters):
    """Replay frozen Elo and efficiency forecasts with the same prior-day venue edge."""
    days = _days(_ordered(games))
    elo = _elo_margins(days, parameters.elo_k, parameters.elo_carry)
    eff = _efficiency_margins(days, parameters.ridge)
    for day in days:
        for game in day.games:
            venue = game.a_home * day.home_edge
            e, f = next(elo), next(eff)
            yield Record(game.season, game.day, game.a_home, e - venue, f - venue,
                         abs(e - game.margin), abs(f - game.margin))


def elo_strength(record):
    return abs(record.elo_gap)


def mean_strength(record):
    return (abs(record.elo_gap) + abs(record.eff_gap)) / 2


def cut_points(values, quantiles):
    """Lower nearest-rank quantiles of training-only values. Outcomes are never read."""
    ordered = sorted(values)
    if not ordered:
        raise ValueError("cut points require training games")
    last = len(ordered) - 1
    return tuple(ordered[int(q * last)] for q in quantiles)


def venue_class(gap, a_home):
    """Orient the venue to the pregame rating favorite. Ties go to the home side."""
    if a_home == 0:
        return "neutral"
    return "favorite_home" if gap * a_home >= 0 else "favorite_away"


def mismatch_type(record, cuts, strength=elo_strength, venue=True):
    magnitude = bisect_right(cuts, strength(record))
    return (magnitude, venue_class(record.elo_gap, record.a_home)) if venue else (magnitude, "any")


def _stats(records, classify):
    stats = defaultdict(lambda: [0, 0.0])
    for record in records:
        cell = stats[classify(record)]
        cell[0] += 1
        cell[1] += record.advantage
    return {key: tuple(value) for key, value in stats.items()}


def common_support(counts_m, counts_w, minimum=MIN_TYPE_GAMES):
    """Keep types with enough holdout games in both leagues. Uses counts only."""
    return tuple(sorted(t for t in set(counts_m) | set(counts_w)
                        if counts_m.get(t, 0) >= minimum and counts_w.get(t, 0) >= minimum))


def decompose(stats_m, stats_w, support):
    """Symmetric Kitagawa split of mean(W) - mean(M) over the supplied types.

    stats map type -> (games, summed advantage). Returns None if a supplied
    type is empty in either league, or if no types are supplied.
    """
    if not support or any(stats_m.get(t, (0,))[0] == 0 or stats_w.get(t, (0,))[0] == 0 for t in support):
        return None
    n_m = sum(stats_m[t][0] for t in support)
    n_w = sum(stats_w[t][0] for t in support)
    composition = within = 0.0
    for t in support:
        w_m, w_w = stats_m[t][0] / n_m, stats_w[t][0] / n_w
        a_m, a_w = stats_m[t][1] / stats_m[t][0], stats_w[t][1] / stats_w[t][0]
        composition += (w_w - w_m) * (a_w + a_m) / 2
        within += (w_w + w_m) / 2 * (a_w - a_m)
    mean_m = fsum(stats_m[t][1] for t in support) / n_m
    mean_w = fsum(stats_w[t][1] for t in support) / n_w
    gap = mean_w - mean_m
    return {"mean_advantage_m": mean_m, "mean_advantage_w": mean_w, "gap": gap,
            "composition": composition, "within_type": within,
            "composition_share": composition / gap if gap else None}


def _percentile(values):
    values = sorted(values)
    if not values:
        return None
    last = len(values) - 1
    return values[int(.025 * last)], values[int(.975 * last)]


def season_week_draws(week_keys, draws=DRAWS, seed=SEED):
    """Resample whole calendar weeks with replacement inside each season."""
    by_season = defaultdict(list)
    for key in sorted(week_keys):
        by_season[key[0]].append(key)
    rng = Random(seed)
    return [[key for season in sorted(by_season) for key in rng.choices(by_season[season], k=len(by_season[season]))]
            for _ in range(draws)]


def block_bootstrap(records_m, records_w, classify, support, draws=DRAWS, seed=SEED):
    """Joint paired season-week blocks: one draw reuses the same weeks in both leagues."""
    blocks = {"M": defaultdict(list), "W": defaultdict(list)}
    for league, records in (("M", records_m), ("W", records_w)):
        for record in records:
            blocks[league][record.week].append(record)
    block_stats = {league: {week: _stats(rows, classify) for week, rows in weeks.items()}
                   for league, weeks in blocks.items()}
    keys = set(blocks["M"]) | set(blocks["W"])
    results, skipped = [], 0
    for draw in season_week_draws(keys, draws, seed):
        totals = {"M": defaultdict(lambda: [0, 0.0]), "W": defaultdict(lambda: [0, 0.0])}
        for week in draw:
            for league in ("M", "W"):
                for t, (n, s) in block_stats[league].get(week, {}).items():
                    cell = totals[league][t]
                    cell[0] += n
                    cell[1] += s
        result = decompose({t: tuple(v) for t, v in totals["M"].items()},
                           {t: tuple(v) for t, v in totals["W"].items()}, support)
        if result is None:
            skipped += 1
        else:
            results.append(result)
    out = {"draws": draws, "seed": seed, "blocks": len(keys), "draws_with_empty_type": skipped}
    for name in ("gap", "composition", "within_type", "composition_share"):
        out[name] = _percentile([r[name] for r in results if r[name] is not None])
    out["draws_with_nonpositive_gap"] = sum(r["gap"] <= 0 for r in results)
    return out


def _type_table(stats_m, stats_w, support):
    n_m = sum(stats_m[t][0] for t in support)
    n_w = sum(stats_w[t][0] for t in support)
    rows = []
    for t in support:
        (gm, sm), (gw, sw) = stats_m[t], stats_w[t]
        rows.append({"magnitude_bin": t[0], "venue": t[1], "games_m": gm, "games_w": gw,
                     "share_m": gm / n_m, "share_w": gw / n_w,
                     "advantage_m": sm / gm, "advantage_w": sw / gw})
    return rows


def analyze(records_m, records_w, *, quantiles=SEXTILES, strength=elo_strength, venue=True,
            intervals=True, draws=DRAWS, minimum=MIN_TYPE_GAMES):
    """Fix cuts on training games, pick support from holdout counts, then decompose."""
    training = [strength(r) for r in (*records_m, *records_w) if r.season < CALIBRATION_START]
    cuts = cut_points(training, quantiles)
    held_m = [r for r in records_m if r.season in HOLDOUT_SEASONS]
    held_w = [r for r in records_w if r.season in HOLDOUT_SEASONS]

    def classify(record):
        return mismatch_type(record, cuts, strength, venue)

    stats_m, stats_w = _stats(held_m, classify), _stats(held_w, classify)
    support = common_support({t: v[0] for t, v in stats_m.items()}, {t: v[0] for t, v in stats_w.items()}, minimum)
    on_m = sum(stats_m[t][0] for t in support)
    on_w = sum(stats_w[t][0] for t in support)
    result = {"cut_points": cuts, "types_defined": (len(quantiles) + 1) * (len(VENUES) if venue else 1),
              "types_on_support": len(support), "games_on_support": {"M": on_m, "W": on_w},
              "games_off_support": {"M": len(held_m) - on_m, "W": len(held_w) - on_w},
              "point": decompose(stats_m, stats_w, support), "by_type": _type_table(stats_m, stats_w, support)}
    if intervals:
        result["intervals"] = block_bootstrap(held_m, held_w, classify, support, draws)
    by_season = {}
    for year in HOLDOUT_SEASONS:
        sm = _stats((r for r in held_m if r.season == year), classify)
        sw = _stats((r for r in held_w if r.season == year), classify)
        present = tuple(t for t in support if t in sm and t in sw)
        by_season[year] = dict(decompose(sm, sw, present) or {}, types=len(present))
    result["by_season"] = by_season
    return result


def reproduction(records, league):
    held = [r for r in records if r.season in HOLDOUT_SEASONS]
    n = len(held)
    elo, eff = fsum(r.elo_error for r in held) / n, fsum(r.eff_error for r in held) / n
    published = PUBLISHED[league]
    return {"n": n, "elo_mae": elo, "efficiency_mae": eff, "mean_advantage": eff - elo,
            "matches_published": (n == published["n"] and round(elo, 3) == published["elo_mae"]
                                  and round(eff, 3) == published["efficiency_mae"])}


def verdict(primary, sensitivities):
    """Pre-registered decision rule on the composition share of the on-support gap."""
    share = primary["point"]["composition_share"]
    ci = primary.get("intervals", {}).get("composition_share")
    if share is None or ci is None:
        return {"label": "withheld", "robust": False}
    if share >= .5 and ci[0] > .5:
        label = "mostly_composition"
    elif share < .5 and ci[1] < .5:
        label = "mostly_within_type"
    else:
        label = "inconclusive"
    shares = [s["point"]["composition_share"] for s in sensitivities.values()]
    robust = label != "inconclusive" and all(
        value is not None and (value >= .5) == (share >= .5) for value in shares)
    return {"label": label, "robust": robust}


def run(records_m, records_w, draws=DRAWS):
    primary = analyze(records_m, records_w, draws=draws)
    sensitivities = {
        "magnitude_only": analyze(records_m, records_w, venue=False, draws=draws),
        "model_neutral_strength": analyze(records_m, records_w, strength=mean_strength, draws=draws),
        "deciles_by_venue": analyze(records_m, records_w, quantiles=DECILES, draws=draws),
    }
    full = {league: reproduction(records, league) for league, records in (("M", records_m), ("W", records_w))}
    return {"scope": "womens_elo_gap_decomposition", "estimand": "mean(|eff err| - |elo err|), W minus M",
            "frozen_parameters": {k: v.__dict__ for k, v in FROZEN.items()},
            "holdout_seasons": HOLDOUT_SEASONS, "training_seasons_before": CALIBRATION_START,
            "full_sample": dict(full, gap=full["W"]["mean_advantage"] - full["M"]["mean_advantage"]),
            "primary": primary, "sensitivities": sensitivities,
            "verdict": verdict(primary, sensitivities)}


def load_records(archive_path, league):
    with ZipFile(archive_path) as archive:
        teams = _load_teams(archive, league)
        games = list(map(model_game, primary_games(_load_games(archive, teams, league))))
    return list(league_records(games, FROZEN[league]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="path to the approved local competition ZIP")
    parser.add_argument("--draws", type=int, default=DRAWS)
    args = parser.parse_args()
    try:
        source_sha = _file_digest(args.archive)
        records = {league: load_records(args.archive, league) for league in ("M", "W")}
        if _file_digest(args.archive) != source_sha:
            raise ValueError("archive changed during evaluation")
        report = run(records["M"], records["W"], draws=args.draws)
        if not all(report["full_sample"][league]["matches_published"] for league in ("M", "W")):
            report = {"scope": report["scope"], "full_sample": report["full_sample"],
                      "withheld": "reproduction_gate_failed"}
        report["source_sha256"] = source_sha
        print(json.dumps(report, sort_keys=True, allow_nan=False, default=list))
    except (OSError, ValueError, KeyError, BadZipFile) as error:
        parser.exit(1, f"Decomposition stopped ({type(error).__name__}). Check the archive and coverage.\n")


if __name__ == "__main__":
    main()

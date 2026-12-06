"""Aggregate-only audit of the frozen 2025 retrospective. Uses local inputs."""
from collections import Counter, defaultdict
import csv
from datetime import date, timedelta
from itertools import groupby
import json
from math import ceil
from random import Random
from statistics import mean
import sys

import historical
import results_pass_audit

SPLIT = date(2024, 12, 15)
SEED = 20261206
DRAWS = 10_000
BLOCK_DAYS = (2, 4, 7)
MIN_GROUP = 20


def require(condition, message):
    if not condition:
        raise ValueError(message)


def paired_errors(games):
    incumbent = historical.walk_forward(games, SPLIT)
    predictions = iter(incumbent)
    ratings = defaultdict(float)
    played = Counter()
    home_margins = []
    paired = []
    for day, group in groupby(sorted(games, key=lambda g: (g.day, g.id)), key=lambda g: g.day):
        today = list(group)
        edge = mean(home_margins) if home_margins else 0.0
        updates = defaultdict(float)
        for game in today:
            # Exact rolling comparator from results_pass_audit.retrospective.
            rolling = ratings[game.home] - ratings[game.away] + (0.0 if game.neutral else edge)
            if day >= SPLIT and home_margins and min(played[game.home], played[game.away]) >= 5:
                reference = next(predictions)
                require((reference.day, reference.actual) == (day, game.margin), "pair ordering")
                estimate = reference.predictions["recent_margin_plus_home_edge"]
                paired.append((game, abs(estimate - game.margin), abs(rolling - game.margin)))
            step = 0.10 * (game.margin - rolling)
            updates[game.home] += step
            updates[game.away] -= step
        for team, increment in updates.items():
            ratings[team] += increment
        for game in today:
            played.update((game.home, game.away))
            if not game.neutral:
                home_margins.append(game.margin)
    require(next(predictions, None) is None, "unmatched incumbent results")
    return paired


def metrics(rows):
    return {
        "pairs": len(rows),
        "incumbent_mae": mean(row[1] for row in rows),
        "rolling_mae": mean(row[2] for row in rows),
        "mean_paired_delta_incumbent_minus_rolling": mean(a - b for _, a, b in rows),
    }


def percentile(sorted_values, p):
    index = (len(sorted_values) - 1) * p
    lower = int(index)
    fraction = index - lower
    return sorted_values[lower] + fraction * (sorted_values[ceil(index)] - sorted_values[lower])


def resample(daily, days):
    blocks = [
        (sum(count for count, _ in daily[start:start + days]),
         sum(total for _, total in daily[start:start + days]))
        for start in range(len(daily) - days + 1)
    ]
    if len(daily) // days < 2:
        return {"block_days": days, "status": "fewer than two nonoverlapping calendar blocks"}
    blocks_per_draw = ceil(len(daily) / days)
    rng = Random(SEED)
    values = []
    for _ in range(DRAWS):
        pick = [blocks[rng.randrange(len(blocks))] for _ in range(blocks_per_draw)]
        count = sum(n for n, _ in pick)
        if count:
            values.append(sum(total for _, total in pick) / count)
    values.sort()
    return {
        "block_days": days,
        "overlapping_starts": len(blocks),
        "nonoverlapping_blocks_floor": len(daily) // days,
        "empty_blocks": sum(n == 0 for n, _ in blocks),
        "blocks_per_draw": blocks_per_draw,
        "empty_draws_discarded": DRAWS - len(values),
        "percentile_95": [percentile(values, p) for p in (0.025, 0.975)] if values else None,
    }


def subgroup(available, paired, key, labels):
    eligible = Counter(key(game) for game in available)
    groups = defaultdict(list)
    for row in paired:
        groups[key(row[0])].append(row)
    # Suppress the whole partition if a group could be recovered by subtraction.
    if any(len(groups[label]) < MIN_GROUP for label in labels):
        return {"status": "partition suppressed for small paired groups"}
    return {label: {"eligible_holdout": eligible[label], **metrics(groups[label])} for label in labels}


def audit():
    path = results_pass_audit.DATA / "cbbd-season-2025-capped.csv"
    games, excluded, manifest, _ = historical.load_exports([path])
    original = results_pass_audit.retrospective()
    paired = paired_errors(games)
    available = [game for game in games if game.day >= SPLIT]
    observed = metrics(paired)
    require(original["incumbent_documented_aggregate_matches"], "archive differs from frozen manifest")
    require(observed["pairs"] == original["n"] == 795, "pair count changed")
    require({game.id for game, _, _ in paired} == {game.id for game in available}, "holdout coverage changed")
    for new, old in (
        ("incumbent_mae", "candidate_mae"),
        ("rolling_mae", "rolling_mae"),
        ("mean_paired_delta_incumbent_minus_rolling", "paired_delta_candidate_minus_rolling"),
    ):
        require(round(observed[new], 6) == original[old], "comparator differs from frozen audit")

    conference = {}
    eligible_ids = {game.id for game in games}
    covered_labels = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["Id"] in eligible_ids:
                home = row["HomeConference"].strip()
                away = row["AwayConference"].strip()
                conference[row["Id"]] = "same_label" if home == away else "different_label"
                if row["StartDate"][:10] >= SPLIT.isoformat():
                    covered_labels.update((home, away))
    day_deltas = defaultdict(list)
    for game, incumbent, rolling in paired:
        day_deltas[game.day].append(incumbent - rolling)
    first, last = min(day_deltas), max(day_deltas)
    calendar = [day_deltas.get(first + timedelta(days=i), []) for i in range((last - first).days + 1)]
    daily = [(len(deltas), sum(deltas)) for deltas in calendar]

    return {
        "scope": "Retrospective archive only. Earlier UTC game dates do not establish original finalization, publication or revision availability. No capture timestamp is established by the checked-in manifest.",
        "archive": {
            "rows": manifest[0]["rows"],
            "eligible": len(games),
            "excluded": excluded,
            "first_eligible_utc_game_day": original["first_utc_day"],
            "last_eligible_utc_game_day": original["last_utc_day"],
            "coverage_limit": "3,000-row cap reached; January 8 UTC may be partial. No completed-season or nationwide coverage established.",
        },
        "walk_forward": {
            "test_from_utc_inclusive": SPLIT.isoformat(),
            "last_initial_training_utc_day": original["last_training_day"],
            "first_scored_utc_day": first.isoformat(),
            "last_scored_utc_day": last.isoformat(),
            "eligible_holdout": len(available),
            "history_or_edge_exclusions_in_holdout": len(available) - len(paired),
            "matched_coverage_fraction": len(paired) / len(available),
            "rule": "Both models use the five-prior-games-per-team eligibility and require prior hosted games for edge history. They predict before all updates for each UTC day, then update with that day's archived finals. Earlier held-out days can update later dates. Parameters stay fixed.",
            **observed,
        },
        "resampling": {
            "calendar_days": len(calendar),
            "days_with_pairs": len(day_deltas),
            "draws_requested_per_length": DRAWS,
            "seed_reset_per_length": SEED,
            "rule": "Overlapping full contiguous UTC calendar blocks, no wrap; sample ceil(calendar days / block length) whole blocks uniformly with replacement. Keep all paired errors in sampled blocks and weight by games. Discard all-empty draws without redrawing. Linear interpolation at empirical 2.5th and 97.5th percentiles.",
            "intervals_points": [resample(daily, days) for days in BLOCK_DAYS],
            "limits": "Descriptive sensitivity only. The short capped window, uneven slates and repeated teams can violate stationarity or induce dependence beyond a block. Edge days have fewer possible block memberships. The seven-day result has few effectively distinct blocks.",
        },
        "grouping_rule": "Fixed groups defined by neutral-site flag and by equality of trimmed nonempty conference labels. Categories use the same holdout and no refit. Suppress a partition with fewer than 20 pairs in any group.",
        "conference_proxy": {
            "archive_distinct_labels": original["observed_conferences"],
            "holdout_distinct_labels": len(covered_labels),
            "limits": "Label presence is the archive eligibility proxy. It does not verify Division I status or conference membership as of tip. No performance estimate for rows missing labels.",
            "groups": subgroup(available, paired, lambda g: conference[g.id], ("same_label", "different_label")),
        },
        "venue": subgroup(available, paired, lambda g: "neutral" if g.neutral else "hosted", ("hosted", "neutral")),
    }


if __name__ == "__main__":
    try:
        print(json.dumps(audit(), indent=2, sort_keys=True, allow_nan=False))
    except Exception as error:
        sys.exit(f"Audit stopped ({type(error).__name__}).")

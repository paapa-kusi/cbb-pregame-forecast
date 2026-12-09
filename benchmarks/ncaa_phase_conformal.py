"""Season-phase-conditional vs. pooled split-conformal margin intervals for NCAA D-I.

Evaluates frozen Margin Elo point forecasts (2003/2010–2016 settings) with
split-conformal absolute-residual quantiles calibrated strictly on 2017–2021
and scored on held-out 2022–2025 games, without 2022–2025 target tuning.
Emits aggregate JSON only (no game keys or raw archive rows).
"""

import argparse
from collections import Counter, defaultdict
from contextlib import nullcontext
from fractions import Fraction
import json
from math import fsum, isfinite, log, sqrt
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from market_eval import _sigmoid
from ncaa_archive import LEAGUES, _int, _load_games, _load_teams, _rows
from ncaa_backtest import CALIBRATION_START, _file_digest, model_game, primary_games
from ncaa_scorecard import (
    HOLDOUT_SEASONS,
    PROBABILITY_FLOOR,
    TRAIN_THROUGH,
    _BLOCK_DAYS,
    _MIN_BLOCKS,
    _interval_metadata,
    _intervals_of_means,
    _resample_weeks,
    fit_scorecard,
)
from ncaa_walkforward import _days, _elo_margins, _ordered

ALPHA = 0.10
TARGET_COVERAGE = 1.0 - ALPHA
PHASES = ("non_conference", "conference_regular", "postseason")
FROZEN_ELO = {"M": (0.1, 0.75), "W": (0.1, 1.0)}
MIN_SHORTFALL_REDUCTION = 0.01
MAX_REL_WIDTH_INFLATION = 0.02
MAX_OVERALL_SHORTFALL_TOLERANCE = 0.01

_CONF_COLUMNS = ("Season", "TeamID", "ConfAbbrev")
_TOURNEY_COLUMNS = ("Season", "ConfAbbrev", "DayNum", "WTeamID", "LTeamID")


def load_phase_metadata(source: str | Path, league: str):
    """Load season-level conference memberships and conference-tournament keys."""
    if league not in LEAGUES:
        raise ValueError("league must be M or W")
    path = Path(source)
    with (ZipFile(path) if path.is_file() else nullcontext(path)) as root:
        conferences = {}
        for row in _rows(root, f"{league}TeamConferences", _CONF_COLUMNS):
            season = _int(row, "Season", 1)
            team = _int(row, "TeamID", 1)
            conf = row["ConfAbbrev"].strip()
            if not conf or conferences.setdefault((season, team), conf) != conf:
                raise row.error("invalid or conflicting ConfAbbrev")
        conf_tourney = set()
        for row in _rows(root, f"{league}ConferenceTourneyGames", _TOURNEY_COLUMNS):
            season = _int(row, "Season", 1)
            day = _int(row, "DayNum")
            w_team = _int(row, "WTeamID", 1)
            l_team = _int(row, "LTeamID", 1)
            if w_team == l_team:
                raise row.error("invalid conference tournament team pair")
            low, high = sorted((w_team, l_team))
            conf_tourney.add((season, day, low, high))
    return conferences, frozenset(conf_tourney)


def classify_phase(source_game, conferences, conf_tourney_keys) -> str:
    """Assign each game to a provably pregame structural phase.

    - postseason: NCAA tournament or conference tournament game.
    - conference_regular: non-tournament regular-season game between two teams
      sharing the same non-independent ('ind') conference.
    - non_conference: all other regular-season games (distinct conferences or
      independent teams).
    """
    low, high = sorted((source_game.a_team_id, source_game.b_team_id))
    key = (source_game.season, source_game.day_num, low, high)
    conf_a = conferences.get((source_game.season, low))
    conf_b = conferences.get((source_game.season, high))
    if conf_a is None or conf_b is None:
        raise ValueError(f"missing conference membership for game {key}")
    if source_game.phase == "tournament" or key in conf_tourney_keys:
        return "postseason"
    if conf_a == conf_b and conf_a != "ind":
        return "conference_regular"
    return "non_conference"


def conformal_quantile(residuals, alpha: float = ALPHA) -> float:
    """Finite-sample split-conformal quantile ceil((n + 1)(1 - alpha))-th residual."""
    if not (isfinite(alpha) and 0.0 < alpha < 1.0):
        raise ValueError("alpha must be in (0, 1)")
    values = sorted(float(r) for r in residuals)
    if not values or any(not isfinite(r) or r < 0.0 for r in values):
        raise ValueError("residuals must be nonempty, finite, and nonnegative")
    n = len(values)
    level = Fraction(1) - Fraction(str(alpha))
    rank = (level.numerator * (n + 1) + level.denominator - 1) // level.denominator
    if rank > n:
        return float("inf")
    return values[rank - 1]


def _percentile(samples):
    if not samples:
        return None
    ordered = sorted(samples)
    last = len(ordered) - 1
    return (ordered[int(0.025 * last)], ordered[int(0.975 * last)])


def _shortfall(coverage: float, target: float) -> float:
    return max(0.0, target - coverage)


def _elo_and_prob_context(records, prob_scale: float):
    n = len(records)
    if not n:
        return {
            "n": 0,
            "mae": None,
            "rmse": None,
            "winner_accuracy": None,
            "brier": None,
            "log_loss": None,
        }
    abs_err = [r["abs_err"] for r in records]
    sq_err = [r["abs_err"] ** 2 for r in records]
    correct = fsum(
        0.5 if r["pred"] == 0 else (r["pred"] > 0) == (r["actual"] > 0)
        for r in records
    )
    probs = [_sigmoid(r["pred"] / prob_scale) for r in records]
    wins = [r["actual"] > 0 for r in records]
    clipped = [min(max(p, PROBABILITY_FLOOR), 1.0 - PROBABILITY_FLOOR) for p in probs]
    return {
        "n": n,
        "mae": fsum(abs_err) / n,
        "rmse": sqrt(fsum(sq_err) / n),
        "winner_accuracy": correct / n,
        "brier": fsum((p - w) ** 2 for p, w in zip(probs, wins, strict=True)) / n,
        "log_loss": -fsum(
            log(p if w else 1.0 - p) for p, w in zip(clipped, wins, strict=True)
        ) / n,
    }


def _summarize_slice(records, week_keys, draws, q_pool, q_by_phase, prob_scale, target):
    """Aggregate conformal and probability metrics for one slice with week-block CIs."""
    n = len(records)
    by_week = defaultdict(list)
    for rec in records:
        by_week[rec["week"]].append(rec)

    counts = [len(by_week[wk]) for wk in week_keys]
    n_blocks = sum(c > 0 for c in counts)

    pool_cov_sums = [fsum(r["cov_pool"] for r in by_week[wk]) for wk in week_keys]
    phase_cov_sums = [fsum(r["cov_phase"] for r in by_week[wk]) for wk in week_keys]
    cov_diff_sums = [fsum(r["cov_phase"] - r["cov_pool"] for r in by_week[wk]) for wk in week_keys]
    phase_w_sums = [fsum(r["width_phase"] for r in by_week[wk]) for wk in week_keys]
    w_diff_sums = [fsum(r["width_phase"] - r["width_pool"] for r in by_week[wk]) for wk in week_keys]

    cov_pool = fsum(pool_cov_sums) / n if n else None
    cov_phase = fsum(phase_cov_sums) / n if n else None
    width_pool = 2.0 * q_pool if n else None
    width_phase = fsum(phase_w_sums) / n if n else None

    if draws is not None and n_blocks >= _MIN_BLOCKS:
        ci_pool, ci_phase, ci_diff, ci_w_phase, ci_w_diff = _intervals_of_means(
            draws, counts, pool_cov_sums, phase_cov_sums, cov_diff_sums, phase_w_sums, w_diff_sums
        )
    else:
        ci_pool = ci_phase = ci_diff = ci_w_phase = ci_w_diff = None

    return {
        "n": n,
        "n_blocks": n_blocks,
        "elo_context": _elo_and_prob_context(records, prob_scale),
        "pooled": {
            "coverage": cov_pool,
            "coverage_ci_95": ci_pool,
            "shortfall": _shortfall(cov_pool, target) if cov_pool is not None else None,
            "mean_width": width_pool,
        },
        "phase_conditional": {
            "coverage": cov_phase,
            "coverage_ci_95": ci_phase,
            "shortfall": _shortfall(cov_phase, target) if cov_phase is not None else None,
            "mean_width": width_phase,
            "mean_width_ci_95": ci_w_phase,
        },
        "paired_phase_minus_pooled": {
            "coverage_change": (cov_phase - cov_pool) if n else None,
            "coverage_change_ci_95": ci_diff,
            "width_change": (width_phase - width_pool) if n else None,
            "width_change_ci_95": ci_w_diff,
            "width_rel_change": ((width_phase - width_pool) / width_pool) if (n and width_pool) else None,
        },
    }


def _worst_phase_summary(records, week_keys, draws, q_pool, q_by_phase, target):
    """Compute worst-phase shortfall and paired bootstrap CIs across all phases."""
    by_phase = {phase: [r for r in records if r["phase"] == phase] for phase in PHASES}
    if any(not rows for rows in by_phase.values()):
        raise ValueError("every declared phase must have at least one holdout game")

    pool_covs = {p: fsum(r["cov_pool"] for r in rows) / len(rows) for p, rows in by_phase.items()}
    phase_covs = {p: fsum(r["cov_phase"] for r in rows) / len(rows) for p, rows in by_phase.items()}

    pool_worst_p = min(PHASES, key=lambda p: (pool_covs[p], p))
    phase_worst_p = min(PHASES, key=lambda p: (phase_covs[p], p))
    pool_worst_sf = _shortfall(pool_covs[pool_worst_p], target)
    phase_worst_sf = _shortfall(phase_covs[phase_worst_p], target)
    sf_change = phase_worst_sf - pool_worst_sf

    n_all = len(records)
    w_pool = 2.0 * q_pool
    w_phase = fsum(r["width_phase"] for r in records) / n_all
    w_change = w_phase - w_pool
    w_rel = w_change / w_pool if w_pool else None

    overall_cov_pool = fsum(r["cov_pool"] for r in records) / n_all
    overall_cov_phase = fsum(r["cov_phase"] for r in records) / n_all

    # Check if every phase has >= _MIN_BLOCKS nonempty blocks for joint bootstrap.
    phase_week_counts = {}
    phase_week_pool = {}
    phase_week_cond = {}
    for p in PHASES:
        wk_map = defaultdict(list)
        for r in by_phase[p]:
            wk_map[r["week"]].append(r)
        phase_week_counts[p] = [len(wk_map[wk]) for wk in week_keys]
        phase_week_pool[p] = [fsum(r["cov_pool"] for r in wk_map[wk]) for wk in week_keys]
        phase_week_cond[p] = [fsum(r["cov_phase"] for r in wk_map[wk]) for wk in week_keys]

    min_phase_blocks = min(sum(c > 0 for c in phase_week_counts[p]) for p in PHASES)

    ci_pool_sf = ci_phase_sf = ci_sf_change = ci_w_change = ci_range_diff = None
    valid_draws = 0
    draws_better = draws_equal = draws_worse = 0
    pool_worst_counts = Counter()
    phase_worst_counts = Counter()
    worse_phase_counts = Counter()
    pool_range = max(pool_covs.values()) - min(pool_covs.values())
    phase_range = max(phase_covs.values()) - min(phase_covs.values())
    if draws is not None and min_phase_blocks >= _MIN_BLOCKS:
        all_by_wk = defaultdict(list)
        for r in records:
            all_by_wk[r["week"]].append(r)
        all_counts = [len(all_by_wk[wk]) for wk in week_keys]
        all_w_diffs = [fsum(r["width_phase"] - r["width_pool"] for r in all_by_wk[wk]) for wk in week_keys]

        boot_pool_sf = []
        boot_phase_sf = []
        boot_sf_diff = []
        boot_w_diff = []
        boot_range_diff = []
        for draw in draws:
            p_covs = {}
            c_covs = {}
            ok = True
            for p in PHASES:
                cnt = sum(map(phase_week_counts[p].__getitem__, draw))
                if cnt == 0:
                    ok = False
                    break
                p_covs[p] = sum(map(phase_week_pool[p].__getitem__, draw)) / cnt
                c_covs[p] = sum(map(phase_week_cond[p].__getitem__, draw)) / cnt
            tot = sum(map(all_counts.__getitem__, draw))
            if not ok or tot == 0:
                continue
            valid_draws += 1
            pw = min(PHASES, key=lambda p: (p_covs[p], p))
            cw = min(PHASES, key=lambda p: (c_covs[p], p))
            pool_worst_counts[pw] += 1
            phase_worst_counts[cw] += 1
            psf = _shortfall(p_covs[pw], target)
            csf = _shortfall(c_covs[cw], target)
            diff = csf - psf
            if diff < 0.0:
                draws_better += 1
            elif diff == 0.0:
                draws_equal += 1
            else:
                draws_worse += 1
                worse_phase_counts[cw] += 1
            boot_pool_sf.append(psf)
            boot_phase_sf.append(csf)
            boot_sf_diff.append(diff)
            boot_w_diff.append(sum(map(all_w_diffs.__getitem__, draw)) / tot)
            boot_range_diff.append(
                (max(c_covs.values()) - min(c_covs.values()))
                - (max(p_covs.values()) - min(p_covs.values()))
            )

        ci_pool_sf = _percentile(boot_pool_sf)
        ci_phase_sf = _percentile(boot_phase_sf)
        ci_sf_change = _percentile(boot_sf_diff)
        ci_w_change = _percentile(boot_w_diff)
        ci_range_diff = _percentile(boot_range_diff)

    shortfall_ok = sf_change <= -MIN_SHORTFALL_REDUCTION
    ci_ok = ci_sf_change is not None and ci_sf_change[1] < 0.0
    width_ok = w_rel is not None and w_rel <= MAX_REL_WIDTH_INFLATION
    overall_ok = (
        overall_cov_phase >= target - MAX_OVERALL_SHORTFALL_TOLERANCE
        or overall_cov_phase >= overall_cov_pool
    )
    return {
        "min_phase_blocks": min_phase_blocks,
        "valid_bootstrap_draws": valid_draws,
        "pooled": {
            "worst_phase": pool_worst_p,
            "worst_phase_coverage": pool_covs[pool_worst_p],
            "worst_phase_shortfall": pool_worst_sf,
            "worst_phase_shortfall_ci_95": ci_pool_sf,
            "overall_coverage": overall_cov_pool,
            "mean_width": w_pool,
        },
        "phase_conditional": {
            "worst_phase": phase_worst_p,
            "worst_phase_coverage": phase_covs[phase_worst_p],
            "worst_phase_shortfall": phase_worst_sf,
            "worst_phase_shortfall_ci_95": ci_phase_sf,
            "overall_coverage": overall_cov_phase,
            "mean_width": w_phase,
        },
        "paired_phase_minus_pooled": {
            "worst_shortfall_change": sf_change,
            "worst_shortfall_change_ci_95": ci_sf_change,
            "mean_width_change": w_change,
            "mean_width_change_ci_95": ci_w_change,
            "mean_width_rel_change": w_rel,
        },
        "diagnostics": {
            "cross_phase_coverage_range_pooled": pool_range,
            "cross_phase_coverage_range_phase_conditional": phase_range,
            "cross_phase_coverage_range_change": phase_range - pool_range,
            "cross_phase_coverage_range_change_ci_95": ci_range_diff,
            "bootstrap_draws_shortfall_reduced": draws_better,
            "bootstrap_draws_shortfall_tied": draws_equal,
            "bootstrap_draws_shortfall_worsened": draws_worse,
            "bootstrap_worst_phase_counts_pooled": dict(pool_worst_counts),
            "bootstrap_worst_phase_counts_phase_conditional": dict(phase_worst_counts),
            "bootstrap_worsened_draw_worst_phase_counts": dict(worse_phase_counts),
        },
        "preregistered_success": {
            "shortfall_reduction_ge_1pp": shortfall_ok,
            "ci_95_upper_below_zero": ci_ok,
            "width_inflation_le_2pct": width_ok,
            "overall_coverage_guard": overall_ok,
            "passed": bool(shortfall_ok and ci_ok and width_ok and overall_ok),
        },
    }


def evaluate_phase_conformal(
    archive_games,
    league: str,
    conferences,
    conf_tourney_keys,
    *,
    alpha: float = ALPHA,
):
    """Run the frozen Elo + 2017–21 conformal calibration + 2022–25 evaluation."""
    if league not in FROZEN_ELO:
        raise ValueError("league must be M or W")
    if not (isfinite(alpha) and 0.0 < alpha < 1.0):
        raise ValueError("alpha must be in (0, 1)")
    target = 1.0 - alpha

    selected_sources = primary_games(archive_games)
    phase_by_key = {}
    normalized = []
    for source in selected_sources:
        game = model_game(source)
        phase_by_key[game.key] = classify_phase(source, conferences, conf_tourney_keys)
        normalized.append(game)

    ordered = _ordered(normalized)
    elo_k, elo_carry = FROZEN_ELO[league]
    elo_preds = list(_elo_margins(_days(ordered), elo_k, elo_carry))

    cal_records = []
    holdout_records = []
    for game, pred in zip(ordered, elo_preds, strict=True):
        rec = {
            "season": game.season,
            "day": game.day,
            "week": (game.season, game.day // _BLOCK_DAYS),
            "key": game.key,
            "phase": phase_by_key[game.key],
            "pred": pred,
            "actual": game.margin,
            "abs_err": abs(game.margin - pred),
        }
        if CALIBRATION_START <= game.season <= TRAIN_THROUGH:
            cal_records.append(rec)
        elif game.season in HOLDOUT_SEASONS:
            holdout_records.append(rec)

    if not cal_records or not holdout_records:
        raise ValueError("archive must cover both 2017–2021 calibration and 2022–2025 holdout")

    # Fit unchanged probability scale strictly on 2017–2021 frozen Elo forecasts.
    cal_score_rows = [
        {
            "season": r["season"],
            "game_key": r["key"],
            "final_margin": r["actual"],
            "model_margins": {"elo": r["pred"]},
            "rank_gaps": {},
        }
        for r in cal_records
    ]
    prob_fit = fit_scorecard([], cal_score_rows)["calibration"]["models"]["elo"]
    prob_scale = prob_fit["scale"]

    # Fit pooled and phase-conditional split-conformal quantiles strictly on 2017–2021.
    q_pool = conformal_quantile((r["abs_err"] for r in cal_records), alpha)
    q_by_phase = {}
    cal_by_phase = {}
    for phase in PHASES:
        rows = [r for r in cal_records if r["phase"] == phase]
        if not rows:
            raise ValueError(f"calibration phase {phase!r} is empty")
        q_p = conformal_quantile((r["abs_err"] for r in rows), alpha)
        q_by_phase[phase] = q_p
        cal_by_phase[phase] = {
            "n": len(rows),
            "mae": fsum(r["abs_err"] for r in rows) / len(rows),
            "rmse": sqrt(fsum(r["abs_err"] ** 2 for r in rows) / len(rows)),
            "quantile": q_p,
            "width": 2.0 * q_p,
        }

    # Score holdout 2022–2025 with frozen quantiles.
    for r in holdout_records:
        q_p = q_by_phase[r["phase"]]
        r["cov_pool"] = 1.0 if r["abs_err"] <= q_pool else 0.0
        r["cov_phase"] = 1.0 if r["abs_err"] <= q_p else 0.0
        r["width_pool"] = 2.0 * q_pool
        r["width_phase"] = 2.0 * q_p

    # Shared week-block bootstrap across all 2022–2025 weeks stratified by season.
    all_week_keys = sorted({r["week"] for r in holdout_records})
    strata = Counter(season for season, _ in all_week_keys)
    if set(strata) != set(HOLDOUT_SEASONS):
        raise ValueError("holdout must include all four seasons 2022–2025")
    pooled_draws = _resample_weeks(tuple(strata[s] for s in HOLDOUT_SEASONS))

    pooled_phases = {
        phase: _summarize_slice(
            [r for r in holdout_records if r["phase"] == phase],
            all_week_keys,
            pooled_draws,
            q_pool,
            q_by_phase,
            prob_scale,
            target,
        )
        for phase in PHASES
    }
    pooled_all = _summarize_slice(
        holdout_records, all_week_keys, pooled_draws, q_pool, q_by_phase, prob_scale, target
    )
    pooled_worst = _worst_phase_summary(
        holdout_records, all_week_keys, pooled_draws, q_pool, q_by_phase, target
    )

    by_season = {}
    for season in HOLDOUT_SEASONS:
        s_records = [r for r in holdout_records if r["season"] == season]
        s_weeks = sorted({r["week"] for r in s_records})
        s_draws = _resample_weeks((len(s_weeks),)) if len(s_weeks) >= _MIN_BLOCKS else None
        by_season[season] = {
            "all": _summarize_slice(
                s_records, s_weeks, s_draws, q_pool, q_by_phase, prob_scale, target
            ),
            "by_phase": {
                phase: _summarize_slice(
                    [r for r in s_records if r["phase"] == phase],
                    s_weeks,
                    s_draws,
                    q_pool,
                    q_by_phase,
                    prob_scale,
                    target,
                )
                for phase in PHASES
            },
            "worst_phase": _worst_phase_summary(
                s_records, s_weeks, s_draws, q_pool, q_by_phase, target
            ),
        }

    return {
        "league": league,
        "protocol": {
            "alpha": alpha,
            "target_coverage": target,
            "phases": list(PHASES),
            "phase_definition": (
                "Provably pregame structural partition from season-level TeamConferences "
                "and tournament designations: postseason (NCAA + conference tourney), "
                "conference_regular (same non-ind conference regular season), "
                "non_conference (all other regular season)."
            ),
            "calibration_seasons": [CALIBRATION_START, TRAIN_THROUGH],
            "holdout_seasons": list(HOLDOUT_SEASONS),
            "frozen_elo": {"elo_k": elo_k, "elo_carry": elo_carry},
            "probability_calibration": prob_fit,
            "success_criterion": {
                "min_worst_shortfall_reduction": MIN_SHORTFALL_REDUCTION,
                "require_ci_95_upper_below_zero": True,
                "max_relative_width_inflation": MAX_REL_WIDTH_INFLATION,
                "max_overall_shortfall_tolerance": MAX_OVERALL_SHORTFALL_TOLERANCE,
            },
            "validity_scope": (
                "No blanket distribution-free conformal guarantee holds across seasons: "
                "consecutive NCAA seasons are non-exchangeable (rule/roster/COVID shifts) "
                "and Elo updates sequentially within and across seasons."
            ),
        },
        "calibration_2017_2021": {
            "pooled": {
                "n": len(cal_records),
                "mae": fsum(r["abs_err"] for r in cal_records) / len(cal_records),
                "rmse": sqrt(fsum(r["abs_err"] ** 2 for r in cal_records) / len(cal_records)),
                "quantile": q_pool,
                "width": 2.0 * q_pool,
            },
            "by_phase": cal_by_phase,
        },
        "holdout_2022_2025": {
            "pooled": {
                "all": pooled_all,
                "by_phase": pooled_phases,
                "worst_phase": pooled_worst,
            },
            "by_season": by_season,
        },
        **_interval_metadata(True),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="path to approved local competition ZIP or CSV dir")
    parser.add_argument("--league", required=True, choices=LEAGUES)
    parser.add_argument("--alpha", type=float, default=ALPHA, help="nominal miscoverage (default 0.10)")
    args = parser.parse_args()
    try:
        source = args.archive
        source_sha = _file_digest(source) if source.is_file() else None
        with (ZipFile(source) if source.is_file() else nullcontext(source)) as root:
            teams = _load_teams(root, args.league)
            games = _load_games(root, teams, args.league)
        conferences, conf_tourney = load_phase_metadata(source, args.league)
        report = evaluate_phase_conformal(
            games, args.league, conferences, conf_tourney, alpha=args.alpha
        )
        if source_sha is not None:
            if _file_digest(source) != source_sha:
                raise ValueError("archive changed during evaluation")
            report["source"] = {
                "competition": "march-machine-learning-mania-2026",
                "sha256": source_sha,
            }
        print(json.dumps(report, sort_keys=True, allow_nan=False))
    except (OSError, ValueError, KeyError, BadZipFile) as error:
        parser.exit(1, f"Phase conformal evaluation stopped ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()

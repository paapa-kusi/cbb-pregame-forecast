"""Pure retrospective fitting and aggregate scoring for completed games.

Each input mapping has season (ending year), game_key (stable hashable ID),
final_margin (team A minus team B), and optional model_margins, rank_gaps
and closing_margin. The first two optional fields map names to signed
numbers. Ordinal gaps are rank_B minus rank_A. Omit unavailable predictions
and use None or omit closing_margin when an accepted game-level close is
unavailable. Adapters own as-of eligibility and the closing-line join.
"""

from collections import Counter, defaultdict
from math import fsum, isfinite, log, sqrt

from market_eval import MIN_TRAIN_PROB, _ats_result, _sigmoid, calibration, fit_scale, wilson

TRAIN_THROUGH = 2021
HOLDOUT_SEASONS = (2022, 2023, 2024, 2025)
BREAK_EVEN = 0.524
PROBABILITY_FLOOR = 1e-9


def _rows(rows, seasons):
    seen = set()
    for row in rows:
        season = row["season"]
        key = season, row["game_key"]
        if type(season) is not int or season not in seasons:
            raise ValueError("game outside the declared seasons")
        if key in seen:
            raise ValueError("duplicate season and game_key")
        seen.add(key)
        final = row["final_margin"]
        if not isfinite(final) or final == 0:
            raise ValueError("final_margin must be finite and nonzero")
        yield row


def _prediction_values(row, field):
    values = row.get(field, {})
    if any(not isfinite(value) for value in values.values()):
        raise ValueError(f"{field} values must be finite")
    return values


def _ordinal_predictions(gaps, fitted):
    return {
        name: fitted[name]["slope"] * gap
        for name, gap in gaps.items() if name in fitted
    }


def _fit_calibrations(pairs):
    fits = {}
    for name, sample in sorted(pairs.items()):
        if len(sample) >= MIN_TRAIN_PROB:
            scale, loss = fit_scale(sample)
            fits[name] = {"n": len(sample), "scale": scale, "log_loss": loss}
    return fits


def fit_scorecard(ordinal_rows, calibration_rows):
    """Fit slopes through the origin, then fit probability scales on later seasons.

    Both blocks must end by 2021. Calibration model margins must have been
    generated with settings frozen before the calibration block. Scale fitting
    uses the existing 2–40 point grid and minimum of five predictions per
    predictor. Callers may supply empty blocks to disable the corresponding fits.
    """
    training = range(1, TRAIN_THROUGH + 1)
    last_ordinal_season = 0
    gaps = {}
    for row in _rows(ordinal_rows, training):
        last_ordinal_season = max(row["season"], last_ordinal_season)
        for name, gap in _prediction_values(row, "rank_gaps").items():
            n, sum_squared, cross_product = gaps.get(name, (0, 0, 0))
            gaps[name] = (n + 1, sum_squared + gap * gap, cross_product + gap * row["final_margin"])
    ordinal = {name: {"n": n, "slope": cross_product / squared}
               for name, (n, squared, cross_product) in sorted(gaps.items()) if squared}
    calibration_rows = _rows(calibration_rows, range(last_ordinal_season + 1, TRAIN_THROUGH + 1))

    models, ordinals = defaultdict(list), defaultdict(list)
    for row in calibration_rows:
        won = row["final_margin"] > 0
        for name, margin in _prediction_values(row, "model_margins").items():
            models[name].append((margin, won))
        gaps = _prediction_values(row, "rank_gaps")
        for name, margin in _ordinal_predictions(gaps, ordinal).items():
            ordinals[name].append((margin, won))
    return {"ordinal": ordinal, "calibration": {
        "models": _fit_calibrations(models), "ordinals": _fit_calibrations(ordinals),
    }}


def _metrics(rows, field, name, fit=None):
    pairs = [(row[field][name], row["final_margin"]) for row in rows]
    n = len(pairs)
    scores = {
        "n": n, "mae": None, "rmse": None, "winner_accuracy": None,
        "probability_n": 0, "brier": None, "log_loss": None, "reliability": None,
    }
    if not n:
        return scores
    errors = [pred - final for pred, final in pairs]
    correct = fsum(.5 if pred == 0 else (pred > 0) == (final > 0) for pred, final in pairs)
    scores.update(mae=fsum(map(abs, errors)) / n, rmse=sqrt(fsum(err * err for err in errors) / n),
                  winner_accuracy=correct / n)
    if fit is not None:
        scores.update(_probability_metrics(pairs, fit["scale"]))
    return scores


def _probability_metrics(pairs, scale):
    n = len(pairs)
    # Use the same capped logistic probability and log-loss floor as fit_scale.
    probs = [_sigmoid(pred / scale) for pred, _ in pairs]
    wins = [final > 0 for _, final in pairs]
    bins, _ = calibration(probs, wins)
    clipped = [min(max(p, PROBABILITY_FLOOR), 1 - PROBABILITY_FLOOR) for p in probs]
    return dict(
        probability_n=n,
        brier=fsum((p - won) ** 2 for p, won in zip(probs, wins)) / n,
        log_loss=-fsum(log(p if won else 1 - p) for p, won in zip(clipped, wins)) / n,
        reliability=bins,
    )


def _report(groups, summarize):
    return {
        "by_season": {season: summarize(rows) for season, rows in groups.items()},
        "pooled": summarize([row for rows in groups.values() for row in rows]),
    }


def _cover(available, total):
    return {"available": available, "missing": total - available, "rate": available / total if total else None}


def _coverage(groups, field, names):
    return {
        name: {season: _cover(sum(name in row[field] for row in rows), len(rows))
               for season, rows in groups.items()}
        for name in names
    }


def _common(groups, field, names):
    return {
        season: [row for row in rows if names and all(name in row[field] for name in names)]
        for season, rows in groups.items()
    }


def _score_predictors(groups, field, names, fits):
    return _report(groups, lambda rows: {
        name: _metrics(rows, field, name, fits.get(name)) for name in names
    })


def _brier_rank(scores):
    if any(score["brier"] is None for score in scores.values()):
        return None
    result = {}
    previous = None
    for position, (name, score) in enumerate(sorted(scores.items(), key=lambda item: (item[1]["brier"], item[0])), 1):
        if score["brier"] != previous:
            rank = position
            previous = score["brier"]
        result[name] = rank
    return result


def _ordinal_cohort(groups, eligible, names, excluded, fitted, models):
    common = _common(eligible, "rank_gaps", names)
    matched = {season: len(rows) for season, rows in common.items()}
    below_floor = [season for season, count in matched.items()
                   if count < max(100, (len(groups[season]) + 1) // 2)]
    missing_fit = [name for name in names if name not in fitted["ordinal"]]
    fits = fitted["calibration"]["ordinals"]
    result = {
        "systems": names, "excluded": excluded, "matched": matched,
        "seasons_below_floor": below_floor, "systems_without_margin_fit": missing_fit,
        "systems_without_calibration": [name for name in names if name not in fits],
        "scores": None, "model_scores": None, "brier_rank": None, "combined_brier_rank": None,
    }
    if names and not any((below_floor, missing_fit)):
        result.update(_ordinal_scores(common, names, models, fitted["calibration"]))
    return result


def _ordinal_scores(common, names, models, fits):
    scores = _score_predictors(common, "ordinal_margins", names, fits["ordinals"])
    model_scores = _score_predictors(common, "model_margins", models, fits["models"])
    combined = {f"ordinal:{name}": row for name, row in scores["pooled"].items()}
    combined.update({f"model:{name}": row for name, row in model_scores["pooled"].items()})
    return dict(scores=scores, model_scores=model_scores, brier_rank=_brier_rank(scores["pooled"]),
                combined_brier_rank=_brier_rank(combined))


def _ats(rows, name):
    tally = Counter(_ats_result(row["model_margins"][name], row["close"]["line"], row["final_margin"])
                    for row in rows)
    wins, losses = tally["win"], tally["loss"]
    decided = wins + losses
    interval = wilson(wins, decided) if decided else None
    comparison = None
    if interval is not None:
        low, high = interval
        comparison = "above" if low > BREAK_EVEN else "below" if high < BREAK_EVEN else "inconclusive"
    return {"wins": wins, "losses": losses, "pushes": tally["push"], "no_bets": tally["no_bet"],
            "decided": decided, "win_rate": wins / decided if decided else None,
            "wilson_95": interval, "break_even": BREAK_EVEN, "vs_break_even": comparison}


def _group_rows(rows, seasons, models, systems, ordinal):
    groups = {season: [] for season in seasons}
    for row in _rows(rows, groups):
        close = row.get("closing_margin")
        if close is not None and not isfinite(close):
            raise ValueError("closing_margin must be finite")
        gaps = _prediction_values(row, "rank_gaps")
        margins = _prediction_values(row, "model_margins")
        models.update(margins)
        systems.update(gaps)
        groups[row["season"]].append({
            "final_margin": row["final_margin"],
            "model_margins": margins,
            "rank_gaps": gaps,
            "ordinal_margins": _ordinal_predictions(gaps, ordinal),
            "close": {} if close is None else {"line": close},
        })

    return groups, sorted(models), sorted(systems)


def _coverage_exclusions(ordinal_coverage):
    return {
        name: "coverage_below_90_percent" for name, counts in ordinal_coverage.items()
        if any(count["rate"] is None or count["rate"] < .9 for count in counts.values())
    }


def score_seasons(rows, fitted, *, seasons=HOLDOUT_SEASONS, systems=(), models=()):
    """Score frozen fits and emit pooled and per-season aggregates only.

    Supply the full eligible game universe, including games with no forecasts.
    The optional systems and models inventories include codes absent from every
    input row. Every observed code is also included. Model scores match all
    model margins. The market block intersects that set with accepted closes.
    Each ordinal cohort matches its own systems. The Brier leaderboard uses
    exact ties and competition ranking, with code order within each tie.
    Zero margins receive half credit for winner accuracy.
    """
    seasons = sorted(set(seasons))
    if not seasons or any(type(season) is not int or season <= TRAIN_THROUGH for season in seasons):
        raise ValueError("declare holdout seasons after 2021")
    groups, names, codes = _group_rows(rows, seasons, set(models), set(systems), fitted["ordinal"])
    ordinal_coverage = _coverage(groups, "rank_gaps", codes)
    excluded = _coverage_exclusions(ordinal_coverage)
    secondary = [name for name in codes if name not in excluded]
    model_groups = _common(groups, "model_margins", names)
    market_groups = _common(model_groups, "close", ["line"])
    ordinal_groups = model_groups if names else groups
    model_fits = fitted["calibration"]["models"]
    return {
        "eligible": {season: len(group) for season, group in groups.items()},
        "coverage": {"models": _coverage(groups, "model_margins", names), "ordinals": ordinal_coverage},
        "models": _score_predictors(model_groups, "model_margins", names, model_fits),
        "ordinals": {
            "all": _ordinal_cohort(groups, ordinal_groups, codes, {}, fitted, names),
            "secondary": _ordinal_cohort(groups, ordinal_groups, secondary, excluded, fitted, names),
        },
        "market": {
            "coverage": _coverage(groups, "close", ["line"])["line"],
            "scores": _score_predictors(market_groups, "model_margins", names, model_fits),
            "closing": _report(market_groups, lambda group: _metrics(group, "close", "line")),
            "ats": _report(market_groups, lambda group: {name: _ats(group, name) for name in names}),
            "clv": None, "clv_reason": "eligible_earlier_quote_unavailable",
        },
    }

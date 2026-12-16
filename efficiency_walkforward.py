"""Strict walk-forward backtest of efficiency_model against the published Elo baseline.

    python3 -B efficiency_walkforward.py --league M [--archive ZIP_OR_DIR]
    python3 -B efficiency_walkforward.py --league M --tune [--write]

Targets are the same regular-season and NCAA tournament games, seasons ending
2022-2025, that docs/season-results.md scores (the archive's detailed-results
rows). History is every compact-results final (regular season, NCAA and
secondary tournaments) from strictly earlier days. Parameters come frozen from
model_params.json, which `--tune` reproduces: it loads only seasons ending
2021 or earlier and runs a coordinate search scored on 2013-2021 walk-forward
forecasts, so test-season outcomes cannot reach the parameters.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from io import TextIOWrapper
import json
from math import sqrt
from pathlib import Path
import sys
import time
from zipfile import ZipFile

import numpy as np

from efficiency_model import PARAMS_PATH, GameTable, load_params, median_map_features, walk_forward

HOLDOUT = (2022, 2023, 2024, 2025)
TUNE_SEASONS = tuple(range(2013, 2022))
DEFAULT_ARCHIVE = Path("private-data/kaggle/march-machine-learning-mania-2026.zip")
_COMPACT = ("RegularSeasonCompactResults", "NCAATourneyCompactResults",
            "SecondaryTourneyCompactResults")
_DETAILED = ("RegularSeasonDetailedResults", "NCAATourneyDetailedResults")


def _read(root, name):
    if isinstance(root, ZipFile):
        with TextIOWrapper(root.open(name), encoding="utf-8-sig", newline="") as f:
            yield from csv.DictReader(f)
    else:
        with (root / name).open(newline="", encoding="utf-8-sig") as f:
            yield from csv.DictReader(f)


def _game(row):
    w, lo = int(row["WTeamID"]), int(row["LTeamID"])
    ws, ls = int(row["WScore"]), int(row["LScore"])
    loc = row["WLoc"]
    # Neutral games are oriented with the lower team ID as nominal home.
    if loc == "H" or (loc == "N" and w < lo):
        home, away, hs, as_ = w, lo, ws, ls
    else:
        home, away, hs, as_ = lo, w, ls, ws
    return int(row["Season"]), int(row["DayNum"]), home, away, loc == "N", hs, as_


def load(archive: Path, league: str, *, last_season=HOLDOUT[-1]):
    """Return (table of compact finals, mask of games in the detailed-results set)."""
    with (ZipFile(archive) if archive.is_file() else _Dir(archive)) as root:
        games = {}
        for stem in _COMPACT:
            for row in _read(root, f"{league}{stem}.csv"):
                g = _game(row)
                if g[0] <= last_season:
                    games.setdefault((g[0], g[1], g[2], g[3]), g)
        detailed = {}
        for stem in _DETAILED:
            for row in _read(root, f"{league}{stem}.csv"):
                g = _game(row)
                if g[0] <= last_season:
                    poss = [int(row[f"{s}FGA"]) - int(row[f"{s}OR"]) + int(row[f"{s}TO"])
                            + 0.475 * int(row[f"{s}FTA"]) for s in "WL"]
                    detailed[(g[0], g[1], g[2], g[3])] = sum(poss) / 2
    keys = sorted(games)
    poss = [detailed.get(k, np.nan) for k in keys]
    table = GameTable(*zip(*(games[k] for k in keys)), possessions=poss)
    detail_keys = set(detailed)
    in_detail = np.array([k in detail_keys for k in zip(table.season.tolist(), table.day.tolist(),
                                                         table.home.tolist(), table.away.tolist())])
    return table, in_detail


class _Dir:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self.path

    def __exit__(self, *exc):
        return False


def elo_margins(table, k=0.1, carry=0.75):
    """Margin Elo exactly as ncaa_walkforward._elo_margins, on the detailed-results game set.

    Returns home-minus-away margins; the running home edge is the prior-day
    mean hosted margin over that same game set.
    """
    from ncaa_walkforward import Game, _days, _elo_margins
    games, pos = [], []
    for i in range(len(table)):
        h, a = int(table.home[i]), int(table.away[i])
        site = 0 if table.neutral[i] else 1
        if h < a:
            g = Game(int(table.season[i]), int(table.day[i]), h, a, site,
                     int(table.home_score[i]), int(table.away_score[i]), None, None)
            sign = 1
        else:
            g = Game(int(table.season[i]), int(table.day[i]), a, h, -site,
                     int(table.away_score[i]), int(table.home_score[i]), None, None)
            sign = -1
        games.append(g)
        pos.append(sign)
    order = sorted(range(len(games)), key=lambda i: games[i].key)
    ordered = [games[i] for i in order]
    out = np.empty(len(games))
    for i, m in zip(order, _elo_margins(_days(ordered), k, carry)):
        out[i] = m * pos[i]
    return out


def reliability(prob, won, bins=5):
    edges = np.linspace(0, 1, bins + 1)
    rows = []
    idx = np.clip(np.digitize(prob, edges[1:-1]), 0, bins - 1)
    for b in range(bins):
        sel = idx == b
        if sel.any():
            rows.append({"bin": f"{edges[b]:.0%}-{edges[b + 1]:.0%}", "n": int(sel.sum()),
                         "mean_forecast": round(float(prob[sel].mean()), 4),
                         "observed": round(float(won[sel].mean()), 4)})
    return rows


def block_bootstrap(diff, season, day, *, draws=2000, seed=20261207, block_days=7):
    """95% interval for mean(diff), resampling 7-day blocks within each season."""
    keys = season * 100 + day // block_days
    uniq, inv = np.unique(keys, return_inverse=True)
    sums = np.bincount(inv, weights=diff)
    counts = np.bincount(inv)
    block_season = uniq // 100
    rng = np.random.default_rng(seed)
    groups = [np.flatnonzero(block_season == s) for s in np.unique(block_season)]
    means = np.empty(draws)
    for d in range(draws):
        pick = np.concatenate([rng.choice(g, size=len(g)) for g in groups])
        means[d] = sums[pick].sum() / counts[pick].sum()
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def season_bootstrap(diff, season, *, draws=2000, seed=20261207):
    """95% interval for mean(diff), resampling whole seasons (only 4 blocks: crude)."""
    uniq, inv = np.unique(season, return_inverse=True)
    sums = np.bincount(inv, weights=diff)
    counts = np.bincount(inv)
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(uniq), size=(draws, len(uniq)))
    means = sums[pick].sum(1) / counts[pick].sum(1)
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def summarize(table, sel, margin, prob, elo):
    actual = table.margin[sel]
    err = margin[sel] - actual
    won = (actual > 0).astype(float)
    elo_err = elo[sel] - actual
    diff = np.abs(err) - np.abs(elo_err)
    seasons = table.season[sel]
    out = {
        "n": int(sel.sum()),
        "mae": round(float(np.abs(err).mean()), 4),
        "rmse": round(float(sqrt(np.mean(err ** 2))), 4),
        "brier": round(float(np.mean((prob[sel] - won) ** 2)), 4),
        "winner_accuracy": round(float(np.mean((margin[sel] > 0) == (actual > 0))), 4),
        "elo_mae": round(float(np.abs(elo_err).mean()), 4),
        "mae_minus_elo": round(float(diff.mean()), 4),
        "mae_minus_elo_ci95_week_blocks": [round(x, 4) for x in block_bootstrap(diff, seasons, table.day[sel])],
        "mae_minus_elo_ci95_season_blocks": [round(x, 4) for x in season_bootstrap(diff, seasons)],
        "calibration": reliability(prob[sel], won),
        "by_season": {},
    }
    for s in np.unique(seasons):
        m = seasons == s
        out["by_season"][int(s)] = {"n": int(m.sum()), "mae": round(float(np.abs(err[m]).mean()), 4),
                                    "elo_mae": round(float(np.abs(elo_err[m]).mean()), 4),
                                    "brier": round(float(np.mean((prob[sel][m] - won[m]) ** 2)), 4)}
    return out


ELO_SETTINGS = {"M": (0.1, 0.75), "W": (0.1, 1.0)}  # docs/season-results.md, tuned through 2016


def run(archive, league, params):
    table, in_detail = load(archive, league)
    target = in_detail & np.isin(table.season, HOLDOUT)
    t0 = time.time()
    # Walk forward without the median map, then apply it: identical to what
    # forecast_table returns, and it also gives the unmapped (ridge) margin.
    raw_params = {k: v for k, v in params.items() if k != "median_map"}
    raw, total, prob = walk_forward(table, target, raw_params)
    elapsed = time.time() - t0
    margin = raw.copy()
    if params.get("median_map"):
        margin[target] = median_map_features(raw[target]) @ np.asarray(params["median_map"])
    elo_full = np.full(len(table), np.nan)
    det = np.flatnonzero(in_detail)
    elo_full[det] = elo_margins(_subset(table, det), *ELO_SETTINGS[league])
    report = summarize(table, target, margin, prob, elo_full)
    report["total_mae"] = round(float(np.abs(total[target] - table.total[target]).mean()), 4)
    report["unmapped_mae"] = round(float(np.abs(raw[target] - table.margin[target]).mean()), 4)
    report.update(league=league, walk_forward_seconds=round(elapsed, 1), params=params)
    return report


def _subset(table, idx):
    return GameTable(table.season[idx], table.day[idx], table.home[idx], table.away[idx],
                     table.neutral[idx], table.home_score[idx], table.away_score[idx],
                     table.possessions[idx])

# Starting point and coordinate grids for --tune. tau > 0 always ages the prior too.
START = dict(lam=5.0, lam_new=2.0, carry1=0.7, carry2=0.1, carry3=0.0, newcomer=-8.0, home0=3.5,
             total0=140.0, total_carry=0.6, total_lam_mult=1.0, lam_global=10.0, cap=35.0,
             tau=0.0, decay_prior=True, tempo_alpha=0.0, rest=False, lam_team_home=0.0,
             team_home_carry=1.0, lookback=6, margin_scale=1.0, conf_carry=0.0, prior_decay_tau=0.0,
             sigma=11.0, sigma_early=0.0, sigma_games=8.0)
TOTAL_GRID = (("total_carry", (0.4, 0.6, 0.8, 1.0)), ("total_lam_mult", (0.5, 1.0, 2.0)))
MARGIN_GRID = (
    ("carry1", (0.7, 0.8, 0.9)), ("carry2", (0.0, 0.1, 0.2)), ("carry3", (0.0, 0.1)),
    ("lam", (3.0, 4.0, 5.0, 6.0)), ("lam_new", (1.0, 2.0, 4.0)), ("cap", (35.0, 45.0, 60.0, 1000.0)),
    ("tau", (0.0, 100.0, 150.0, 250.0)), ("margin_scale", (0.9, 0.95, 1.0)),
    ("tempo_alpha", (0.0, 0.5, 1.0)), ("rest", (False, True)), ("lam_team_home", (0.0, 100.0, 300.0)),
    ("conf_carry", (0.0, 0.1, 0.2)), ("prior_decay_tau", (0.0, 200.0, 400.0)),
)
SIGMA_GRID = dict(sigma=np.arange(9.0, 15.01, 0.25), sigma_early=(0.0, 0.1, 0.2, 0.3, 0.4),
                  sigma_games=(4.0, 8.0, 16.0))
_WORKER = {}


def _init_worker(table, target):
    _WORKER.update(table=table, target=target)


def _evaluate(params):
    t, target = _WORKER["table"], _WORKER["target"]
    margin, total, _ = walk_forward(t, target, params)
    return (float(np.abs(margin[target] - t.margin[target]).mean()),
            float(np.abs(total[target] - t.total[target]).mean()), margin)


def games_played_before(t):
    """Per game: each side's games on earlier days of the same season."""
    n = len(t)
    team = np.concatenate([t.home, t.away])
    s = np.concatenate([t.season, t.season])
    d = np.concatenate([t.day, t.day])
    order = np.lexsort((d, team, s))
    start = np.r_[True, (team[order][1:] != team[order][:-1]) | (s[order][1:] != s[order][:-1])]
    group_start = np.maximum.accumulate(np.where(start, np.arange(2 * n), 0))
    count = np.empty(2 * n, np.int64)
    count[order] = np.arange(2 * n) - group_start
    return count[:n], count[n:]


def _fit_sigma(t, target, margin):
    """Grid-search the win-probability sigma by Brier on training forecasts."""
    from efficiency_model import _normal_cdf, _sigma
    ph, pa = games_played_before(t)
    won = (t.margin[target] > 0).astype(float)
    m = margin[target]
    best = None
    for early in SIGMA_GRID["sigma_early"]:
        for games in SIGMA_GRID["sigma_games"]:
            for sigma in SIGMA_GRID["sigma"]:
                p = dict(sigma=float(sigma), sigma_early=float(early), sigma_games=float(games))
                prob = _normal_cdf(m / _sigma(p, ph[target], pa[target]))
                brier = float(np.mean((prob - won) ** 2))
                if best is None or brier < best[0] - 1e-12:
                    best = (brier, p)
    return best


def lad(X, y, iters=100, floor=0.25):
    """Least-absolute-deviation fit by IRLS (deterministic; residual floor `floor`)."""
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    for _ in range(iters):
        w = 1.0 / np.maximum(np.abs(y - X @ beta), floor)
        beta = np.linalg.solve(X.T @ (X * w[:, None]) + 1e-9 * np.eye(X.shape[1]), X.T @ (w * y))
    return beta


def _fit_median_map(t, target, margin):
    """LAD map from training ridge margins to outcomes, plus its leave-one-season-out MAE."""
    X, y, seasons = median_map_features(margin[target]), t.margin[target], t.season[target]
    held = np.empty(len(y))
    for s in np.unique(seasons):
        out = seasons == s
        held[out] = X[out] @ lad(X[~out], y[~out])
    coef = lad(X, y)
    return [round(float(c), 6) for c in coef], float(np.abs(held - y).mean()), float(np.abs(X @ coef - y).mean())


_FITTED = ("sigma", "sigma_early", "sigma_games", "median_map")


def tune(archive, league, workers=6, log=sys.stderr, start=None):
    """Coordinate search on 2013-2021 forecasts; data after 2021 is never loaded.

    `start` (default START) is the starting point; fields fitted after the search
    (sigma, median map) are dropped from it and missing fields come from START.
    """
    table, in_detail = load(archive, league, last_season=TUNE_SEASONS[-1])
    target = in_detail & np.isin(table.season, TUNE_SEASONS)
    start = dict(START, **{k: v for k, v in (start or {}).items() if k not in _FITTED})
    params = dict(start)
    seen = {}
    with ProcessPoolExecutor(workers, initializer=_init_worker, initargs=(table, target)) as pool:
        def run(candidates):
            todo = [c for c in candidates if json.dumps(c, sort_keys=True) not in seen]
            for c, r in zip(todo, pool.map(_evaluate, todo)):
                seen[json.dumps(c, sort_keys=True)] = r
                print(json.dumps({"params": {k: c[k] for k in sorted(c) if c[k] != start[k]},
                                  "mae": round(r[0], 4), "total_mae": round(r[1], 4)}), file=log, flush=True)
            return [seen[json.dumps(c, sort_keys=True)] for c in candidates]

        def descend(grid, score, passes):
            nonlocal params
            for _ in range(passes):
                changed = False
                for name, values in grid:
                    candidates = [dict(params, **{name: v}) for v in values]
                    scores = [score(r) for r in run(candidates)]
                    current = score(run([params])[0])
                    best = int(np.argmin(scores))
                    if scores[best] < current - 1e-9:
                        params, changed = candidates[best], True
                if not changed:
                    break

        descend(TOTAL_GRID, lambda r: r[1], 1)
        descend(MARGIN_GRID, lambda r: r[0], 2)
        mae, total_mae, margin = run([params])[0]
    brier, sigma = _fit_sigma(table, target, margin)
    params.update(sigma)
    params["median_map"], map_loso_mae, map_mae = _fit_median_map(table, target, margin)
    elo = np.full(len(table), np.nan)
    det = np.flatnonzero(in_detail)
    elo[det] = elo_margins(_subset(table, det), *ELO_SETTINGS[league])
    return {"params": params, "provenance": {
        "tuned_on_seasons": f"{TUNE_SEASONS[0]}-{TUNE_SEASONS[-1]}", "tuning_games": int(target.sum()),
        "last_season_loaded": TUNE_SEASONS[-1], "train_mae": round(mae, 4),
        "train_total_mae": round(total_mae, 4), "train_brier": round(brier, 4),
        "train_mae_median_map": round(map_mae, 4), "train_mae_median_map_loso": round(map_loso_mae, 4),
        "train_elo_mae_same_games": round(float(np.abs(elo[target] - table.margin[target]).mean()), 4),
        "configs_evaluated": len(seen), "start_params": {k: start[k] for k in sorted(start)},
        "method": "coordinate search (totals 1 pass by total MAE, margins up to 2 passes by MAE), "
                  "then sigma grid by Brier, then a LAD median map on the training margins; "
                  "see efficiency_walkforward.py START/GRIDs"}}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--league", choices=("M", "W"), required=True)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--tune", action="store_true", help="re-derive parameters from seasons <= 2021")
    parser.add_argument("--write", action="store_true", help="with --tune, store the result in model_params.json")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--start-from", type=Path, help="with --tune, start the search from this params JSON's "
                        "league entry (e.g. a committed model_params.json) instead of START")
    args = parser.parse_args()
    if args.tune:
        start = json.loads(args.start_from.read_text())[args.league]["params"] if args.start_from else None
        report = tune(args.archive, args.league, args.workers, start=start)
        if args.write:
            stored = json.loads(PARAMS_PATH.read_text()) if PARAMS_PATH.exists() else {}
            stored[args.league] = report
            PARAMS_PATH.write_text(json.dumps(stored, indent=1, sort_keys=True) + "\n")
        json.dump(report, sys.stdout, indent=1)
        print()
        return
    report = run(args.archive, args.league, load_params(args.league))
    json.dump(report, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()

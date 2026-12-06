"""Chronological market evaluator (standard library only, no network, no file reads except the CLI input).

INPUT CONTRACT  (schema "market-eval/1", JSON)
{
  "schema": "market-eval/1",
  "data_label": "synthetic" | "real",
  "split": {
    "train_seasons": ["2024"], "test_seasons": ["2025"],      # disjoint season labels
    "freeze_utc": "...Z",       # all train tips < freeze_utc <= all test tips; fitting sees results with available_utc < freeze_utc
    "scored_as_of_utc": "...Z", # >= freeze_utc; test outcomes are the latest revision with available_utc < this
    "close_window_minutes": 90, # optional; a close line must be the latest snapshot observed in [tip-window, tip)
    "seed": 0,                  # optional; seeds the bootstrap
    "market_source": "book-x"   # optional; the ONE odds source whose snapshots may be used. Absent => market unsupported
  },
  "games": [{
    "game_id": "unique non-blank", "season": "label", "home": "team", "away": "team", "neutral": false,
    "tip_utc": "...Z",
    "schedule_observed_utc": "...Z",                 # strictly before tip_utc
    "result_revisions": [{                           # final / box-score revisions with explicit availability
        "revision_id": "non-blank", "available_utc": "...Z",   # strictly after tip_utc; unique per game
        "home_score": int, "away_score": int,                  # no ties
        "box": {"possessions": float > 0}                      # optional; enables the efficiency model
    }],
    "odds": [{"observed_utc": "...Z", "source": "non-blank",   # only snapshots strictly before tip are ever used
              "home_margin_line": float}],                      # expected home margin, multiple of 0.5 (home favoured > 0)
    "incumbent": [{"observed_utc": "...Z", "pred_margin": float}]   # optional prior-system forecasts, used as given
  }]
}
Timestamps are strict UTC: YYYY-MM-DDTHH:MM:SS[.ffffff]Z. Information is usable for a forecast at tip T only if its
time is strictly < T (so an item stamped exactly at T is excluded). A game's score at cutoff C is its latest revision
with available_utc < C, so corrections only matter once available. Everything is deterministic and order-independent.

CLI:  python3 market_eval.py input.json   -> JSON report on stdout (exit 2 + message on stderr when invalid).
Python: evaluate(doc) -> report (the only place closing quotes are scored);
        forecasts(doc, retrospective_only=True) -> pre-tip forecasts per test game, cutoff = that game's tip, no market quote;
        close_quotes(doc) -> evaluation-only closing quotes; validation_forecasts(doc, params) -> as-of train predictions.
Only seasons listed in the split are read; other seasons are counted and dropped before any fitting or history lookup.
Training features are strictly as-of each validation tip (site edge included). Hyperparameters are then frozen for test.
The market is a spread only: no market win probability/Brier is ever produced (needs a moneyline, not supported).
Known limits: intervals assume independent games (no block resampling); cost is quadratic in games per season.
"""
import json
import math
import random
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product

SCHEMA = "market-eval/1"
MODELS = ("zero", "site_edge", "incumbent", "elo", "efficiency", "market")
ELO_K_GRID = (0.02, 0.05, 0.1, 0.2)
ELO_CARRY_GRID = (0.5, 0.75, 1.0)   # season-to-season shrinkage of ratings toward the league mean (0)
EFF_LAMBDA_GRID = (5.0, 15.0, 40.0)  # ridge shrinkage (pseudo-games) for efficiency/tempo ratings
PROB_SCALES = tuple(range(2, 41))   # logistic scale (points) grid
MIN_TRAIN_PROB = 5
MAX_SCORE = 400
POSS_RANGE = (20.0, 200.0)
MAX_LINE = 100.0
MAX_PRED = 200.0
MAX_WINDOW_MIN = 10080
MIN_SEGMENT_N = 5
BOOTSTRAP_B = 2000
CAL_BINS = 5

_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")


class ValidationError(ValueError):
    pass


def _ts(v, where):
    if not isinstance(v, str) or not _TS.match(v):
        raise ValidationError(f"{where}: expected strict UTC timestamp YYYY-MM-DDTHH:MM:SSZ, got {v!r}")
    body = v[:-1]
    frac = ""
    if "." in body:
        body, frac = body.split(".")
    try:
        dt = datetime.strptime(body + "." + frac.ljust(6, "0"), "%Y-%m-%dT%H:%M:%S.%f")
    except ValueError as e:
        raise ValidationError(f"{where}: {e}") from None
    return dt.replace(tzinfo=timezone.utc)


def _name(v, where):
    if not isinstance(v, str) or not v.strip():
        raise ValidationError(f"{where}: must be a non-blank string")
    return v


def _score(v, where):
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= MAX_SCORE:
        raise ValidationError(f"{where}: score must be an integer in 0..{MAX_SCORE}")
    return v


def _bounded(v, lo, hi, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise ValidationError(f"{where}: must be within [{lo}, {hi}]")
    return float(v)


def _items(raw, key, where, required=False):
    """A list of objects. Missing optional key -> []; null, objects, scalars and non-object items are rejected."""
    if key not in raw:
        if required:
            raise ValidationError(f"{where}.{key} is required")
        return []
    v = raw[key]
    if not isinstance(v, list):
        raise ValidationError(f"{where}.{key} must be a list")
    for i, x in enumerate(v):
        if not isinstance(x, dict):
            raise ValidationError(f"{where}.{key}[{i}] must be an object")
    return v


class Game:
    __slots__ = ("id", "season", "home", "away", "neutral", "tip", "revs", "odds", "inc")


def _claim(seen, key, msg):
    """Record key in seen; a repeat is a validation error."""
    if key in seen:
        raise ValidationError(msg)
    seen.add(key)


def _split_object(doc):
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValidationError(f"schema must be {SCHEMA!r}")
    if doc.get("data_label") not in ("synthetic", "real"):
        raise ValidationError("data_label must be 'synthetic' or 'real'")
    sp = doc.get("split")
    if not isinstance(sp, dict):
        raise ValidationError("split must be an object")
    return sp


def _seasons(sp):
    lists = []
    for nm in ("train_seasons", "test_seasons"):
        v = sp.get(nm)
        if not isinstance(v, list) or not v:
            raise ValidationError(f"split.{nm} must be a non-empty list")
        for s in v:
            _name(s, f"split.{nm}")
        lists.append(v)
    if set(lists[0]) & set(lists[1]):
        raise ValidationError("split train_seasons and test_seasons must be disjoint")
    return lists


def _split_times(sp):
    freeze = _ts(sp.get("freeze_utc"), "split.freeze_utc")
    as_of = _ts(sp.get("scored_as_of_utc"), "split.scored_as_of_utc")
    if as_of < freeze:
        raise ValidationError("split.scored_as_of_utc must be >= freeze_utc")
    return freeze, as_of


def _split_options(sp):
    window = _bounded(sp.get("close_window_minutes", 90), 0.001, MAX_WINDOW_MIN, "split.close_window_minutes")
    seed = sp.get("seed", 0)
    if isinstance(seed, bool) or not isinstance(seed, int) or abs(seed) > 2 ** 31:
        raise ValidationError("split.seed must be an integer within +-2**31")
    source = _name(sp["market_source"], "split.market_source") if "market_source" in sp else None
    return float(window), seed, source


def _possessions(r, rw):
    if "box" not in r:
        return None
    if not isinstance(r["box"], dict):
        raise ValidationError(f"{rw}.box must be an object")
    return _bounded(r["box"].get("possessions"), *POSS_RANGE, f"{rw}.box.possessions")


def _revision(r, rw, tip, rid, avs):
    rev_id = _name(r.get("revision_id"), f"{rw}.revision_id")
    av = _ts(r.get("available_utc"), f"{rw}.available_utc")
    if not av > tip:
        raise ValidationError(f"{rw}.available_utc must be strictly after tip_utc")
    _claim(rid, rev_id, f"{rw}: duplicate revision_id {rev_id!r}")
    _claim(avs, av, f"{rw}: duplicate available_utc within game")
    hs, as_ = _score(r.get("home_score"), f"{rw}.home_score"), _score(r.get("away_score"), f"{rw}.away_score")
    if hs == as_:
        raise ValidationError(f"{rw}: tie scores are not valid basketball results")
    return (av, rev_id, hs, as_, _possessions(r, rw))


def _odds_row(o, ow, t, seen):
    src = _name(o.get("source"), f"{ow}.source")
    line = _bounded(o.get("home_margin_line"), -MAX_LINE, MAX_LINE, f"{ow}.home_margin_line")
    if line * 2 != int(line * 2):
        raise ValidationError(f"{ow}.home_margin_line must be a multiple of 0.5")
    _claim(seen, (t, src), f"{ow}: duplicate observed_utc for source {src!r} within game odds")
    return (t, line, src)


def _incumbent_row(o, ow, t, seen):
    _claim(seen, t, f"{ow}: duplicate observed_utc within game incumbent")
    return (t, _bounded(o.get("pred_margin"), -MAX_PRED, MAX_PRED, f"{ow}.pred_margin"))


def _series(raw, key, w, row):
    """Sorted rows for an optional list of timestamped objects; row(o, where, observed, seen) builds one."""
    seen = set()
    rows = []
    for j, o in enumerate(_items(raw, key, w)):
        ow = f"{w}.{key}[{j}]"
        rows.append(row(o, ow, _ts(o.get("observed_utc"), f"{ow}.observed_utc"), seen))
    return sorted(rows)


def _game(raw, w, seen):
    if not isinstance(raw, dict):
        raise ValidationError(f"{w}: must be an object")
    g = Game()
    g.id = _name(raw.get("game_id"), f"{w}.game_id")
    _claim(seen, g.id, f"duplicate game_id {g.id!r}")
    g.season = _name(raw.get("season"), f"{w}.season")
    g.home, g.away = _name(raw.get("home"), f"{w}.home"), _name(raw.get("away"), f"{w}.away")
    if g.home == g.away:
        raise ValidationError(f"{w}: home and away must differ")
    g.neutral = raw.get("neutral", False)
    if not isinstance(g.neutral, bool):
        raise ValidationError(f"{w}.neutral must be boolean")
    g.tip = _ts(raw.get("tip_utc"), f"{w}.tip_utc")
    if not _ts(raw.get("schedule_observed_utc"), f"{w}.schedule_observed_utc") < g.tip:
        raise ValidationError(f"{w}.schedule_observed_utc must be strictly before tip_utc")
    rid, avs = set(), set()
    g.revs = sorted(_revision(r, f"{w}.result_revisions[{j}]", g.tip, rid, avs)
                    for j, r in enumerate(_items(raw, "result_revisions", w)))
    g.odds = _series(raw, "odds", w, _odds_row)
    g.inc = _series(raw, "incumbent", w, _incumbent_row)
    return g


def _parse_games(games_in):
    if not isinstance(games_in, list) or not games_in:
        raise ValidationError("games must be a non-empty list")
    seen = set()
    return [_game(raw, f"games[{i}]", seen) for i, raw in enumerate(games_in)]


def _check_side(g, train, test, freeze):
    if g.season in train and not g.tip < freeze:
        raise ValidationError(f"train game {g.id}: tip must be before split.freeze_utc")
    if g.season in test and not g.tip >= freeze:
        raise ValidationError(f"test game {g.id}: tip must be at/after split.freeze_utc")


def _scoped_games(games, train, test, freeze):
    """In-split games in (tip, id) order and the count of out-of-split games; checks the freeze boundary."""
    keep = set(train) | set(test)
    kept = sorted((g for g in games if g.season in keep), key=lambda g: (g.tip, g.id))
    for g in kept:
        _check_side(g, train, test, freeze)
    if not any(g.season in train for g in kept) or not any(g.season in test for g in kept):
        raise ValidationError("split needs at least one train game and one test game")
    return kept, len(games) - len(kept)


def normalize(doc):
    sp = _split_object(doc)
    train, test = _seasons(sp)
    freeze, as_of = _split_times(sp)
    window, seed, source = _split_options(sp)
    games, excluded = _scoped_games(_parse_games(doc.get("games")), train, test, freeze)
    return {"games": games, "train": list(train), "test": list(test), "freeze": freeze, "as_of": as_of,
            "window": window, "seed": seed, "label": doc["data_label"], "source": source,
            "excluded_seasons": excluded}


# ---------------------------------------------------------------- information at a cutoff

def _rev_before(g, cutoff):
    """Latest revision with available_utc strictly before cutoff (revs sorted ascending)."""
    best = None
    for r in g.revs:
        if r[0] < cutoff:
            best = r
        else:
            break
    return best


def _known(games, cutoff):
    """[(game, revision)] for games whose result is available strictly before cutoff, in (tip, id) order.
    Availability > tip, so any game with tip >= cutoff is unavailable and iteration can stop."""
    out = []
    for g in games:
        if g.tip >= cutoff:
            break
        r = _rev_before(g, cutoff)
        if r:
            out.append((g, r))
    return out


def close_line(g, window_minutes, source, *, as_of=None):
    """(line|None, status). Latest snapshot of the declared source strictly before tip, qualified only if
    within the close window. Snapshots from any other source are never read."""
    if source is None:
        return None, "no_source"
    cutoff = min(g.tip, as_of) if as_of is not None else g.tip
    prior = [o for o in g.odds if o[2] == source and o[0] < cutoff]
    if not prior:
        return None, "missing"
    t, line, _ = prior[-1]
    if (g.tip - t).total_seconds() > window_minutes * 60:
        return None, "stale"
    return line, "ok"


def incumbent_pred(g, *, as_of=None):
    cutoff = min(g.tip, as_of) if as_of is not None else g.tip
    prior = [o for o in g.inc if o[0] < cutoff]
    return prior[-1][1] if prior else None


# ---------------------------------------------------------------- models

def _margin(rev):
    return rev[2] - rev[3]


def edge_asof(known):
    ms = [_margin(rev) for g, rev in known if not g.neutral]
    return sum(ms) / len(ms) if ms else 0.0


def elo_state(known, k, carry):
    """Replay with a running (as-of) site edge, so no later game informs an earlier update."""
    r, last, s, n = {}, {}, 0.0, 0
    for g, rev in known:
        for t in (g.home, g.away):
            if last.get(t, g.season) != g.season:
                r[t] = r.get(t, 0.0) * carry
            last[t] = g.season
        pred = (0.0 if g.neutral or not n else s / n) + r.get(g.home, 0.0) - r.get(g.away, 0.0)
        err = _margin(rev) - pred
        r[g.home] = r.get(g.home, 0.0) + k * err
        r[g.away] = r.get(g.away, 0.0) - k * err
        if not g.neutral:
            s += _margin(rev)
            n += 1
    return r, last, (s / n if n else 0.0)


def elo_predict(known, g, k, carry):
    r, last, edge = elo_state(known, k, carry)

    def rating(t):
        v = r.get(t, 0.0)
        return v * carry if last.get(t, g.season) != g.season else v
    return (0.0 if g.neutral else edge) + rating(g.home) - rating(g.away)


def _ridge(team, rows, lam, centre, cols, opp):
    """Ridge-shrunk mean of (column - centre - opponent's value) over the team's rows (cols: home/away column)."""
    num = n = 0
    for r in rows:
        side = 0 if r[0] == team else (1 if r[1] == team else None)
        if side is not None:
            num += r[cols[side]] - centre - opp[r[1 - side]]
            n += 1
    return num / (n + lam)


def _eff_ratings(rows, lam):
    """Ridge-shrunk offence, defence and tempo ratings per team, plus the league mean points and possessions."""
    mu = sum(x[2] + x[3] for x in rows) / (2 * len(rows))
    pm = sum(x[4] for x in rows) / len(rows)
    teams = sorted({t for x in rows for t in x[:2]})
    off, dfn, tmp = (dict.fromkeys(teams, 0.0) for _ in range(3))
    for _ in range(25):
        for target, centre, cols, opp in ((off, mu, (2, 3), dfn), (dfn, mu, (3, 2), off), (tmp, pm, (4, 4), tmp)):
            for t in teams:
                target[t] = _ridge(t, rows, lam, centre, cols, opp)
    return off, dfn, tmp, mu, pm


def eff_predict(known, g, lam):
    """Opponent-adjusted offence/defence (points per 100 possessions) and tempo, ridge-shrunk to the league mean."""
    rows = [(gg.home, gg.away, rev[2] / rev[4] * 100, rev[3] / rev[4] * 100, rev[4])
            for gg, rev in known if rev[4] is not None]
    base = 0.0 if g.neutral else edge_asof(known)
    if not rows:
        return base
    off, dfn, tmp, mu, pm = _eff_ratings(rows, lam)
    poss = pm + tmp.get(g.home, 0.0) + tmp.get(g.away, 0.0)
    hp = mu + off.get(g.home, 0.0) + dfn.get(g.away, 0.0)
    ap = mu + off.get(g.away, 0.0) + dfn.get(g.home, 0.0)
    return (hp - ap) * poss / 100.0 + base


def _outcome(g, cutoff):
    r = _rev_before(g, cutoff)
    return None if r is None else _margin(r)


def calibration_start(norm):
    tips = sorted({g.tip for g in norm["games"] if g.season in norm["train"]})
    return tips[len(tips) // 2] if len(tips) > 1 else norm["freeze"]


def _best_mae(grid, train_mae, model):
    """(mae, *args) of the grid point with the lowest train MAE (first wins ties)."""
    best = None
    for args in grid:
        mae = train_mae(lambda g, kn: model(kn, g, *args))
        if best is None or mae < best[0]:
            best = (mae, *args)
    return best


def _fit_defaults(norm, train):
    """No usable early block: predeclared defaults, calibration withheld."""
    if not any(_outcome(g, norm["freeze"]) is not None for g in train):
        raise ValidationError("no train outcomes available before freeze_utc")
    return {"site_edge": round(edge_asof(_known(norm["games"], norm["freeze"])), 6),
            "elo": {"k": 0.1, "carry": 0.75}, "efficiency": None, "train_games_fitted": 0}


def _has_box(fitted, cutoff):
    return any(r and r[4] is not None for r in (_rev_before(g, cutoff) for g, _ in fitted))


def fit(norm):
    games = norm["games"]
    train = [g for g in games if g.season in norm["train"]]
    tune_until = calibration_start(norm)
    fitted = [(g, _outcome(g, tune_until)) for g in train if g.tip < tune_until]
    fitted = [(g, m) for g, m in fitted if m is not None]
    if not fitted:
        return _fit_defaults(norm, train)

    def train_mae(fn):
        err = [abs(m - fn(g, _known(games, g.tip))) for g, m in fitted]
        return sum(err) / len(err)
    mae, k, c = _best_mae(product(ELO_K_GRID, ELO_CARRY_GRID), train_mae, elo_predict)
    params = {"site_edge": round(edge_asof(_known(games, norm["freeze"])), 6),   # frozen; test-game site_edge model
              "elo": {"k": k, "carry": c, "train_mae": round(mae, 6),
                      "grid": {"k": list(ELO_K_GRID), "carry": list(ELO_CARRY_GRID)}},
              "train_games_fitted": len(fitted), "efficiency": None}
    if _has_box(fitted, tune_until):
        mae, lam = _best_mae(((x,) for x in EFF_LAMBDA_GRID), train_mae, eff_predict)
        params["efficiency"] = {"lambda": lam, "train_mae": round(mae, 6)}
    return params


def predict(norm, params, g, validation=False):
    """Pre-tip predictions (no market quote). validation=True: site edge is as-of g's tip; otherwise the frozen
    train edge is used for the site_edge model on test games."""
    known = _known(norm["games"], g.tip)
    edge = edge_asof(known) if validation else params["site_edge"]
    out = {"zero": 0.0, "site_edge": 0.0 if g.neutral else edge,
           "incumbent": incumbent_pred(g),
           "elo": elo_predict(known, g, params["elo"]["k"], params["elo"]["carry"]),
           "efficiency": None}
    if params["efficiency"]:
        out["efficiency"] = eff_predict(known, g, params["efficiency"]["lambda"])
    return out


def _round_preds(p):
    return {k: (None if v is None else round(v, 9)) for k, v in p.items()}


def forecasts(doc, *, retrospective_only):
    """Pre-tip forecasts for every test-season game on a HISTORICAL document. retrospective_only must be True:
    this API never serves live forecasts, and each game's information cutoff is its own tip."""
    if retrospective_only is not True:
        raise ValidationError("forecasts() is retrospective-only; pass retrospective_only=True")
    norm = normalize(doc)
    params = fit(norm)
    games = {}
    for g in norm["games"]:
        if g.season in norm["test"]:
            row = _round_preds(predict(norm, params, g))
            row["cutoff_utc"] = doc_tip(doc, g)
            games[g.id] = row
    return {"retrospective_only": True, "data_label": norm["label"], "params": params, "games": games}


def doc_tip(doc, g):
    return g.tip.strftime("%Y-%m-%dT%H:%M:%S") + (f".{g.tip.microsecond:06d}".rstrip("0") if g.tip.microsecond else "") + "Z"


def validation_forecasts(doc, params=None):
    """Calibration-block forecasts, or diagnostics at caller-supplied fixed parameters."""
    norm = normalize(doc)
    cutoff = calibration_start(norm) if params is None else None
    params = params if params is not None else fit(norm)
    return {g.id: _round_preds(predict(norm, params, g, validation=True)) for g, _ in _validation_games(norm, cutoff)}


def close_quotes(doc):
    """EVALUATION-ONLY closing quotes for test games (never part of a forecast)."""
    norm = normalize(doc)
    out = {}
    for g in norm["games"]:
        if g.season in norm["test"]:
            line, st = close_line(g, norm["window"], norm["source"])
            out[g.id] = {"line": line, "status": st}
    return out


# ---------------------------------------------------------------- statistics

def _r(x):
    return None if x is None else round(x, 6)


def wilson(w, n, z=1.96):
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def bootstrap_mean_ci(vals, seed, label):
    n = len(vals)
    if n < 2:
        return {"state": "unavailable", "reason": "need at least 2 paired games"}
    rng = random.Random(seed)
    means = sorted(sum(vals[rng.randrange(n)] for _ in range(n)) / n for _ in range(BOOTSTRAP_B))
    lo, hi = means[int(0.025 * BOOTSTRAP_B)], means[int(0.975 * BOOTSTRAP_B) - 1]
    m = sum(vals) / n
    lo, hi = min(lo, m), max(hi, m)
    return {"state": "ok", "low": _r(lo), "high": _r(hi),
            "method": f"paired percentile bootstrap over games, B={BOOTSTRAP_B}, seed={seed}; "
                      "treats games as independent (ignores team/date clustering), so it is likely too narrow"}


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, x))))


def fit_scale(pairs):
    """Logistic scale in points minimising train log-loss. pairs: [(pred_margin, home_won)]."""
    best = None
    for s in PROB_SCALES:
        ll = 0.0
        for m, w in pairs:
            p = min(max(_sigmoid(m / s), 1e-9), 1 - 1e-9)
            ll -= math.log(p if w else 1 - p)
        if best is None or ll < best[0] - 1e-12:
            best = (ll, s)
    return best[1], best[0] / len(pairs)


def _cal_bin(probs, wins, b):
    lo, hi = b / CAL_BINS, (b + 1) / CAL_BINS
    idx = [i for i, p in enumerate(probs) if (lo <= p < hi) or (b == CAL_BINS - 1 and p == 1.0)]
    return {"range": [lo, hi], "n": len(idx),
            "mean_predicted": _r(sum(probs[i] for i in idx) / len(idx)) if idx else None,
            "observed_rate": _r(sum(wins[i] for i in idx) / len(idx)) if idx else None}


def calibration(probs, wins):
    bins = [_cal_bin(probs, wins, b) for b in range(CAL_BINS)]
    n = len(probs)
    ece = sum(b["n"] / n * abs(b["mean_predicted"] - b["observed_rate"]) for b in bins if b["n"])
    return bins, ece


# ---------------------------------------------------------------- evaluation

def _market_reason(src):
    return "no_declared_market_source" if src is None else "no_qualified_close_line"


def _unsupported_model(why):
    return {"state": "unsupported", "reason": why, "probability": {"state": "unavailable", "reason": why}}


def _bucket(x, cuts, labels):
    """labels[i] for the first cut that x is below, else the last label."""
    for cut, label in zip(cuts, labels):
        if x < cut:
            return label
    return labels[-1]


def _validation_games(norm, cutoff=None):
    """[(train game, outcome at freeze)] from cutoff on (all train games if None), skipping unresolved ones."""
    rows = [(g, _outcome(g, norm["freeze"])) for g in norm["games"]
            if g.season in norm["train"] and (cutoff is None or g.tip >= cutoff)]
    return [(g, m) for g, m in rows if m is not None]


def _odds_counts(test_games, source, as_of):
    post_tip = other_source = 0
    for game in test_games:
        for observed, _, provider in game.odds:
            if observed < as_of:
                post_tip += game.tip <= observed
                other_source += source is not None and provider != source
    return post_tip, other_source


def _exclusion_counts(norm, test_games):
    post_tip, other_source = _odds_counts(test_games, norm["source"], norm["as_of"])
    return {"test_games_total": len(test_games),
            "season_not_in_split": norm["excluded_seasons"],
            "no_outcome_by_as_of": 0, "no_close_line": 0, "no_close_line_missing": 0,
            "no_close_line_stale": 0, "no_close_line_no_source": 0, "no_incumbent": 0, "excluded_by_requirements": 0,
            "odds_snapshots_not_before_tip": post_tip, "odds_snapshots_other_source": other_source}


def _screen(norm, test_games):
    """Choose the matched cohort and report exclusions across all test games."""
    excl = _exclusion_counts(norm, test_games)
    cand = []
    for g in test_games:
        line, status = close_line(g, norm["window"], norm["source"], as_of=norm["as_of"])
        has_inc = incumbent_pred(g, as_of=norm["as_of"]) is not None
        m = _outcome(g, norm["as_of"])
        if status != "ok":
            excl["no_close_line"] += 1
            excl[f"no_close_line_{status}"] += 1
        excl["no_incumbent"] += not has_inc
        excl["no_outcome_by_as_of"] += m is None
        if m is not None:
            cand.append((g, m, line, status, has_inc))
    kept, market_ok, inc_ok = _select(cand)
    excl["excluded_by_requirements"] = len(cand) - len(kept)
    return kept, market_ok, inc_ok, excl


def _train_pairs(norm, params):
    """As-of train predictions per model -> [(pred_margin, home_won)] (market excluded: spread only)."""
    pairs = {mn: [] for mn in MODELS}
    if not params["train_games_fitted"]:
        return pairs
    for g, m in _validation_games(norm, calibration_start(norm)):
        for mn, v in predict(norm, params, g, validation=True).items():
            if mn != "zero" and v is not None:
                pairs[mn].append((v, m > 0))
    return pairs


def _select(cand):
    """Eligible candidates in id order, plus whether any candidate has a qualified close / an incumbent."""
    market_ok = any(c[3] == "ok" for c in cand)
    inc_ok = any(c[4] for c in cand)
    kept = sorted((c for c in cand if (not market_ok or c[3] == "ok") and (not inc_ok or c[4])),
                  key=lambda c: c[0].id)
    return kept, market_ok, inc_ok


def _context(norm, params, kept, market_ok, inc_ok):
    elig = [(c[0], c[1]) for c in kept]
    ids = [g.id for g, _ in elig]
    preds = {c[0].id: {**predict(norm, params, c[0]), "market": c[2]} for c in kept}
    return {"games": norm["games"], "src": norm["source"], "market_ok": market_ok, "inc_ok": inc_ok,
            "elig": elig, "ids": ids, "digest": sha256("\n".join(ids).encode()).hexdigest()[:16],
            "preds": preds, "params": params, "train_pairs": _train_pairs(norm, params),
            "wins": [1 if m > 0 else 0 for _, m in elig]}


def _unsupported_reason(ctx, mn):
    reasons = {"incumbent": (not ctx["inc_ok"], "no_incumbent_forecasts"),
               "efficiency": (ctx["params"]["efficiency"] is None, "no_box_fields"),
               "market": (not ctx["market_ok"], _market_reason(ctx["src"]))}
    bad, why = reasons.get(mn, (False, ""))
    if bad:
        return why
    return None if ctx["elig"] else "no_eligible_games"


def _metrics(errs, digest):
    n = len(errs)
    return {"n": n, "game_ids_digest": digest, "mae": _r(sum(abs(e) for e in errs) / n),
            "rmse": _r(math.sqrt(sum(e * e for e in errs) / n)), "bias": _r(sum(errs) / n)}


def _ats_result(pred, line, margin):
    if pred == line:
        return "no_bet"
    if margin == line:
        return "push"
    return "win" if (pred > line) == (margin > line) else "loss"


def _ats(ctx, mn):
    """Model picks the side of the closing line it predicts; pushes leave the denominator."""
    if not ctx["market_ok"]:
        return {"state": "unsupported", "reason": _market_reason(ctx["src"])}
    if mn == "market":
        return {"state": "unsupported", "reason": "market_is_the_reference_line"}
    preds = ctx["preds"]
    tally = Counter(_ats_result(preds[g.id][mn], preds[g.id]["market"], m) for g, m in ctx["elig"])
    w, d = tally["win"], tally["win"] + tally["loss"]
    out = {"state": "ok", "wins": w, "losses": tally["loss"], "pushes": tally["push"], "no_bet": tally["no_bet"],
           "decided": d, "denominator": "wins+losses (pushes and no-bet games excluded)",
           "win_rate": _r(w / d) if d else None}
    if not d:
        out["interval_95"] = {"state": "unavailable", "reason": "no decided bets"}
        return out
    lo, hi = wilson(w, d)
    out["interval_95"] = {"low": _r(lo), "high": _r(hi),
        "method": "Wilson score interval on decided bets, assumes independent games; "
                  "break-even at standard -110 pricing is 0.5238"}
    return out


def _probability_ok(probs, wins, fit_info):
    bins, ece = calibration(probs, wins)
    return {"state": "ok", "fit": fit_info,
            "brier": _r(sum((p - w) ** 2 for p, w in zip(probs, wins)) / len(probs)),
            "calibration": bins, "ece": _r(ece)}


def _probability(ctx, mn):
    if mn == "market":
        return {"state": "unavailable", "reason":
            "spread_only_no_moneyline: a market win probability needs a recorded moneyline; "
            "a model-derived conversion of the spread is deliberately not presented as the market's"}
    wins = ctx["wins"]
    if mn == "zero":
        return _probability_ok([0.5] * len(wins), wins,
                               {"train_n": None, "scale": None, "note": "constant 0.5, no fit"})
    tp = ctx["train_pairs"][mn]
    if len(tp) < MIN_TRAIN_PROB:
        return {"state": "unavailable",
                "reason": f"only {len(tp)} train predictions (< {MIN_TRAIN_PROB}) to fit win probabilities"}
    s, ll = fit_scale(tp)
    fit_info = {"train_n": len(tp), "scale": s, "train_logloss": _r(ll),
                "basis": "later training block with hyperparameters frozen before the block",
                "method": "logistic p=1/(1+exp(-pred/scale)); scale from as-of train predictions only, "
                          "then frozen for test"}
    return _probability_ok([_sigmoid(ctx["preds"][g.id][mn] / s) for g, _ in ctx["elig"]], wins, fit_info)


def _model(ctx, mn):
    why = _unsupported_reason(ctx, mn)
    if why:
        return _unsupported_model(why)
    errs = [ctx["preds"][g.id][mn] - m for g, m in ctx["elig"]]
    return {"state": "ok", "metrics": _metrics(errs, ctx["digest"]),
            "ats": _ats(ctx, mn), "probability": _probability(ctx, mn)}


def _pair_entry(d, seed, label):
    eps = 1e-12
    return {"n": len(d), "mae_diff": _r(sum(d) / len(d)), "reading": "negative = model closer than reference",
            "model_better": sum(1 for x in d if x < -eps), "model_worse": sum(1 for x in d if x > eps),
            "tied": sum(1 for x in d if abs(x) <= eps),
            "mae_diff_interval_95": bootstrap_mean_ci(d, seed, label)}


def _paired(ctx, ok_models, seed):
    preds, paired = ctx["preds"], {}
    for ref in (r for r in ("zero", "market") if r in ok_models):
        for mn in (x for x in ok_models if x != ref):
            d = [abs(preds[g.id][mn] - m) - abs(preds[g.id][ref] - m) for g, m in ctx["elig"]]
            paired[f"{mn}_vs_{ref}"] = _pair_entry(d, seed, f"{mn}_vs_{ref}")
    return paired


def _history(games, g):
    kn = _known(games, g.tip)
    return min(sum(1 for gg, _ in kn if t in (gg.home, gg.away)) for t in (g.home, g.away))


def _segment_labels(ctx):
    dims = {"site": lambda g: "neutral" if g.neutral else "home",
            "history_games_min_team": lambda g: _bucket(_history(ctx["games"], g), (3, 10), ("0-2", "3-9", "10+"))}
    if ctx["market_ok"]:
        dims["abs_close_line"] = lambda g: _bucket(abs(ctx["preds"][g.id]["market"]), (5, 10), ("<5", "5-<10", ">=10"))
    return {dim: {g.id: label(g) for g, _ in ctx["elig"]} for dim, label in dims.items()}


def _segment_cell(sid, preds, by_id, ok_models):
    if len(sid) < MIN_SEGMENT_N:
        return {"n": len(sid), "state": "insufficient_n"}
    return {"n": len(sid), "state": "ok",
            "mae": {mn: _r(sum(abs(preds[i][mn] - by_id[i]) for i in sid) / len(sid)) for mn in ok_models}}


def _segments(ctx, ok_models):
    if not ctx["elig"]:
        return {}
    by_id = {g.id: m for g, m in ctx["elig"]}
    out = {}
    for dim, assign in _segment_labels(ctx).items():
        out[dim] = {lab: _segment_cell([i for i in sorted(assign) if assign[i] == lab], ctx["preds"], by_id, ok_models)
                    for lab in sorted(set(assign.values()))}
    return out


def evaluate(doc):
    norm = normalize(doc)
    params = fit(norm)
    test_games = [g for g in norm["games"] if g.season in norm["test"]]
    kept, market_ok, inc_ok, excl = _screen(norm, test_games)
    ctx = _context(norm, params, kept, market_ok, inc_ok)
    models = {mn: _model(ctx, mn) for mn in MODELS}
    ok_models = [mn for mn in MODELS if models[mn]["state"] == "ok"]
    return {
        "schema": "market-eval-report/1", "data_label": norm["label"],
        "measurement_note": "All figures are measured on the supplied input only; they are not estimates of "
                            "real-world performance unless data_label is 'real' and rights/timing were verified upstream.",
        "split": {"train_seasons": norm["train"], "test_seasons": norm["test"],
                  "freeze_utc": doc["split"]["freeze_utc"], "scored_as_of_utc": doc["split"]["scored_as_of_utc"],
                  "close_window_minutes": norm["window"], "market_source": norm["source"]},
        "params": params,
        "eligible": {"n": len(ctx["ids"]), "game_ids": ctx["ids"], "game_ids_digest": ctx["digest"],
                     "rule": "test-season games with an outcome before scored_as_of_utc, plus a qualified close line "
                             "when any candidate has one, plus an incumbent forecast when any candidate has one"},
        "exclusions": excl, "models": models, "paired": _paired(ctx, ok_models, norm["seed"]),
        "segments": _segments(ctx, ok_models),
    }


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: market_eval.py input.json", file=sys.stderr)
        return 2
    try:
        with open(argv[0], encoding="utf-8") as f:
            doc = json.load(f)
        out = json.dumps(evaluate(doc), indent=2, sort_keys=True)
    except (OSError, ValueError, RecursionError) as e:  # ValidationError and JSON errors are ValueErrors
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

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
from datetime import datetime, timezone
from hashlib import sha256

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


def normalize(doc):
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValidationError(f"schema must be {SCHEMA!r}")
    if doc.get("data_label") not in ("synthetic", "real"):
        raise ValidationError("data_label must be 'synthetic' or 'real'")
    sp = doc.get("split")
    if not isinstance(sp, dict):
        raise ValidationError("split must be an object")
    train, test = sp.get("train_seasons"), sp.get("test_seasons")
    for nm, v in (("train_seasons", train), ("test_seasons", test)):
        if not isinstance(v, list) or not v:
            raise ValidationError(f"split.{nm} must be a non-empty list")
        for s in v:
            _name(s, f"split.{nm}")
    if set(train) & set(test):
        raise ValidationError("split train_seasons and test_seasons must be disjoint")
    freeze = _ts(sp.get("freeze_utc"), "split.freeze_utc")
    as_of = _ts(sp.get("scored_as_of_utc"), "split.scored_as_of_utc")
    if as_of < freeze:
        raise ValidationError("split.scored_as_of_utc must be >= freeze_utc")
    window = _bounded(sp.get("close_window_minutes", 90), 0.001, MAX_WINDOW_MIN, "split.close_window_minutes")
    seed = sp.get("seed", 0)
    if isinstance(seed, bool) or not isinstance(seed, int) or abs(seed) > 2 ** 31:
        raise ValidationError("split.seed must be an integer within +-2**31")
    source = sp.get("market_source")
    if "market_source" in sp:
        source = _name(source, "split.market_source")
    games_in = doc.get("games")
    if not isinstance(games_in, list) or not games_in:
        raise ValidationError("games must be a non-empty list")
    games, seen = [], set()
    for i, raw in enumerate(games_in):
        w = f"games[{i}]"
        if not isinstance(raw, dict):
            raise ValidationError(f"{w}: must be an object")
        g = Game()
        g.id = _name(raw.get("game_id"), f"{w}.game_id")
        if g.id in seen:
            raise ValidationError(f"duplicate game_id {g.id!r}")
        seen.add(g.id)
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
        g.revs, rid, avs = [], set(), set()
        for j, r in enumerate(_items(raw, "result_revisions", w)):
            rw = f"{w}.result_revisions[{j}]"
            rev_id = _name(r.get("revision_id"), f"{rw}.revision_id")
            av = _ts(r.get("available_utc"), f"{rw}.available_utc")
            if not av > g.tip:
                raise ValidationError(f"{rw}.available_utc must be strictly after tip_utc")
            if rev_id in rid:
                raise ValidationError(f"{rw}: duplicate revision_id {rev_id!r}")
            if av in avs:
                raise ValidationError(f"{rw}: duplicate available_utc within game")
            rid.add(rev_id)
            avs.add(av)
            hs, as_ = _score(r.get("home_score"), f"{rw}.home_score"), _score(r.get("away_score"), f"{rw}.away_score")
            if hs == as_:
                raise ValidationError(f"{rw}: tie scores are not valid basketball results")
            poss = None
            if "box" in r:
                if not isinstance(r["box"], dict):
                    raise ValidationError(f"{rw}.box must be an object")
                poss = _bounded(r["box"].get("possessions"), *POSS_RANGE, f"{rw}.box.possessions")
            g.revs.append((av, rev_id, hs, as_, poss))
        g.revs.sort()
        g.odds, obs = [], set()
        for j, o in enumerate(_items(raw, "odds", w)):
            ow = f"{w}.odds[{j}]"
            t = _ts(o.get("observed_utc"), f"{ow}.observed_utc")
            src = _name(o.get("source"), f"{ow}.source")
            line = _bounded(o.get("home_margin_line"), -MAX_LINE, MAX_LINE, f"{ow}.home_margin_line")
            if line * 2 != int(line * 2):
                raise ValidationError(f"{ow}.home_margin_line must be a multiple of 0.5")
            if (t, src) in obs:
                raise ValidationError(f"{ow}: duplicate observed_utc for source {src!r} within game odds")
            obs.add((t, src))
            g.odds.append((t, line, src))
        g.odds.sort()
        g.inc, obs = [], set()
        for j, o in enumerate(_items(raw, "incumbent", w)):
            ow = f"{w}.incumbent[{j}]"
            t = _ts(o.get("observed_utc"), f"{ow}.observed_utc")
            if t in obs:
                raise ValidationError(f"{ow}: duplicate observed_utc within game incumbent")
            obs.add(t)
            g.inc.append((t, _bounded(o.get("pred_margin"), -MAX_PRED, MAX_PRED, f"{ow}.pred_margin")))
        g.inc.sort()
        games.append(g)
    keep = set(train) | set(test)
    excluded = sum(1 for g in games if g.season not in keep)
    games = sorted((g for g in games if g.season in keep), key=lambda g: (g.tip, g.id))
    for g in games:
        if g.season in train and not g.tip < freeze:
            raise ValidationError(f"train game {g.id}: tip must be before split.freeze_utc")
        if g.season in test and not g.tip >= freeze:
            raise ValidationError(f"test game {g.id}: tip must be at/after split.freeze_utc")
    if not any(g.season in train for g in games) or not any(g.season in test for g in games):
        raise ValidationError("split needs at least one train game and one test game")
    return {"games": games, "train": list(train), "test": list(test), "freeze": freeze, "as_of": as_of,
            "window": float(window), "seed": seed, "label": doc["data_label"], "source": source,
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


def eff_predict(known, g, lam):
    """Opponent-adjusted offence/defence (points per 100 possessions) and tempo, ridge-shrunk to the league mean."""
    rows = [(gg.home, gg.away, rev[2] / rev[4] * 100, rev[3] / rev[4] * 100, rev[4])
            for gg, rev in known if rev[4] is not None]
    base = 0.0 if g.neutral else edge_asof(known)
    if not rows:
        return base
    mu = sum(x[2] + x[3] for x in rows) / (2 * len(rows))
    pm = sum(x[4] for x in rows) / len(rows)
    teams = sorted({t for x in rows for t in x[:2]})
    off = dict.fromkeys(teams, 0.0)
    dfn = dict.fromkeys(teams, 0.0)
    tmp = dict.fromkeys(teams, 0.0)
    for _ in range(25):
        for t in teams:
            num = n = 0
            for h, a, hp, ap, ps in rows:
                if h == t:
                    num += hp - mu - dfn[a]; n += 1
                elif a == t:
                    num += ap - mu - dfn[h]; n += 1
            off[t] = num / (n + lam)
        for t in teams:
            num = n = 0
            for h, a, hp, ap, ps in rows:
                if h == t:
                    num += ap - mu - off[a]; n += 1
                elif a == t:
                    num += hp - mu - off[h]; n += 1
            dfn[t] = num / (n + lam)
        for t in teams:
            num = n = 0
            for h, a, hp, ap, ps in rows:
                if t in (h, a):
                    num += ps - pm - tmp[a if t == h else h]; n += 1
            tmp[t] = num / (n + lam)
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


def fit(norm):
    games, freeze = norm["games"], norm["freeze"]
    train = [g for g in games if g.season in norm["train"]]
    tune_until = calibration_start(norm)
    fitted = [(g, _outcome(g, tune_until)) for g in train if g.tip < tune_until]
    fitted = [(g, m) for g, m in fitted if m is not None]
    if not fitted:
        # No usable early block. Use predeclared defaults and withhold calibration.
        if not any(_outcome(g, freeze) is not None for g in train):
            raise ValidationError("no train outcomes available before freeze_utc")
        return {"site_edge": round(edge_asof(_known(games, freeze)), 6),
                "elo": {"k": 0.1, "carry": 0.75}, "efficiency": None,
                "train_games_fitted": 0}
    edge = edge_asof(_known(games, freeze))   # frozen; used only for the site_edge model on test games
    has_box = any(r[4] is not None for g, _ in fitted for r in [_rev_before(g, tune_until)] if r)

    def train_mae(fn):
        err = [abs(m - fn(g, _known(games, g.tip))) for g, m in fitted]
        return sum(err) / len(err)
    best = None
    for k in ELO_K_GRID:
        for c in ELO_CARRY_GRID:
            mae = train_mae(lambda g, kn, k=k, c=c: elo_predict(kn, g, k, c))
            if best is None or mae < best[0]:
                best = (mae, k, c)
    params = {"site_edge": round(edge, 6), "elo": {"k": best[1], "carry": best[2],
              "train_mae": round(best[0], 6), "grid": {"k": list(ELO_K_GRID), "carry": list(ELO_CARRY_GRID)}},
              "train_games_fitted": len(fitted)}
    if has_box:
        beff = None
        for lam in EFF_LAMBDA_GRID:
            mae = train_mae(lambda g, kn, lam=lam: eff_predict(kn, g, lam))
            if beff is None or mae < beff[0]:
                beff = (mae, lam)
        params["efficiency"] = {"lambda": beff[1], "train_mae": round(beff[0], 6)}
    else:
        params["efficiency"] = None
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
    return {g.id: _round_preds(predict(norm, params, g, validation=True)) for g in norm["games"]
            if g.season in norm["train"] and (cutoff is None or g.tip >= cutoff)
            and _outcome(g, norm["freeze"]) is not None}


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


def calibration(probs, wins):
    bins = []
    for b in range(CAL_BINS):
        lo, hi = b / CAL_BINS, (b + 1) / CAL_BINS
        idx = [i for i, p in enumerate(probs) if (lo <= p < hi) or (b == CAL_BINS - 1 and p == 1.0)]
        bins.append({"range": [lo, hi], "n": len(idx),
                     "mean_predicted": _r(sum(probs[i] for i in idx) / len(idx)) if idx else None,
                     "observed_rate": _r(sum(wins[i] for i in idx) / len(idx)) if idx else None})
    n = len(probs)
    ece = sum(b["n"] / n * abs(b["mean_predicted"] - b["observed_rate"]) for b in bins if b["n"])
    return bins, ece


# ---------------------------------------------------------------- evaluation

def evaluate(doc):
    norm = normalize(doc)
    params = fit(norm)
    games, window = norm["games"], norm["window"]
    test_games = [g for g in games if g.season in norm["test"]]
    excl = {"test_games_total": len(test_games),
            "season_not_in_split": norm["excluded_seasons"],
            "no_outcome_by_as_of": 0, "no_close_line": 0, "no_close_line_missing": 0,
            "no_close_line_stale": 0, "no_close_line_no_source": 0, "no_incumbent": 0, "excluded_by_requirements": 0,
            "odds_snapshots_not_before_tip": sum(1 for g in test_games for o in g.odds if g.tip <= o[0] < norm["as_of"]),
            "odds_snapshots_other_source": sum(1 for g in test_games for o in g.odds
                                               if o[0] < norm["as_of"] and norm["source"] is not None and o[2] != norm["source"])}
    src = norm["source"]
    close_status = {}
    close_values = {}
    incumbent_available = {}
    cand = []
    for g in test_games:
        close_values[g.id], status = close_line(g, window, src, as_of=norm["as_of"])
        close_status[g.id] = status
        has_incumbent = incumbent_pred(g, as_of=norm["as_of"]) is not None
        incumbent_available[g.id] = has_incumbent
        if status != "ok":
            excl["no_close_line"] += 1
            excl[f"no_close_line_{status}"] += 1
        if not has_incumbent:
            excl["no_incumbent"] += 1
        m = _outcome(g, norm["as_of"])
        if m is None:
            excl["no_outcome_by_as_of"] += 1
        else:
            cand.append((g, m))
    market_ok = any(close_status[g.id] == "ok" for g, _ in cand)
    inc_ok = any(incumbent_available[g.id] for g, _ in cand)
    elig = []
    for g, m in cand:
        if (market_ok and close_status[g.id] != "ok") or (inc_ok and not incumbent_available[g.id]):
            excl["excluded_by_requirements"] += 1
        else:
            elig.append((g, m))
    elig.sort(key=lambda x: x[0].id)
    ids = [g.id for g, _ in elig]
    digest = sha256("\n".join(ids).encode()).hexdigest()[:16]
    preds = {}
    for g, _ in elig:
        preds[g.id] = predict(norm, params, g)
        preds[g.id]["market"] = close_values[g.id]
    # strictly chronological as-of predictions on train games -> logistic scale (market excluded: spread only)
    train_pairs = {mn: [] for mn in MODELS}
    calibration_cutoff = calibration_start(norm)
    for g in games:
        if params["train_games_fitted"] and g.season in norm["train"] and g.tip >= calibration_cutoff:
            m = _outcome(g, norm["freeze"])
            if m is None:
                continue
            p = predict(norm, params, g, validation=True)
            for mn in MODELS:
                if p.get(mn) is not None and mn != "zero":
                    train_pairs[mn].append((p[mn], m > 0))
    models = {}
    unsupported = {
        "incumbent": (not inc_ok, "no_incumbent_forecasts"),
        "efficiency": (params["efficiency"] is None, "no_box_fields"),
        "market": (not market_ok, "no_declared_market_source" if src is None else "no_qualified_close_line"),
    }
    for mn in MODELS:
        bad, why = unsupported.get(mn, (False, ""))
        if bad:
            models[mn] = {"state": "unsupported", "reason": why,
                          "probability": {"state": "unavailable", "reason": why}}
            continue
        if not elig:
            models[mn] = {"state": "unsupported", "reason": "no_eligible_games",
                          "probability": {"state": "unavailable", "reason": "no_eligible_games"}}
            continue
        errs = [preds[g.id][mn] - m for g, m in elig]
        n = len(errs)
        entry = {"state": "ok", "metrics": {
            "n": n, "game_ids_digest": digest, "mae": _r(sum(abs(e) for e in errs) / n),
            "rmse": _r(math.sqrt(sum(e * e for e in errs) / n)), "bias": _r(sum(errs) / n)}}
        # ATS: model picks the side of the closing line it predicts; pushes leave the denominator.
        if not market_ok:
            entry["ats"] = {"state": "unsupported",
                            "reason": "no_declared_market_source" if src is None else "no_qualified_close_line"}
        elif mn == "market":
            entry["ats"] = {"state": "unsupported", "reason": "market_is_the_reference_line"}
        else:
            w = l = p = nb = 0
            for g, m in elig:
                line = preds[g.id]["market"]
                pr = preds[g.id][mn]
                if pr == line:
                    nb += 1
                elif m == line:
                    p += 1
                elif (pr > line) == (m > line):
                    w += 1
                else:
                    l += 1
            d = w + l
            entry["ats"] = {"state": "ok", "wins": w, "losses": l, "pushes": p, "no_bet": nb, "decided": d,
                            "denominator": "wins+losses (pushes and no-bet games excluded)",
                            "win_rate": _r(w / d) if d else None}
            if d:
                lo, hi = wilson(w, d)
                entry["ats"]["interval_95"] = {"low": _r(lo), "high": _r(hi),
                    "method": "Wilson score interval on decided bets, assumes independent games; "
                              "break-even at standard -110 pricing is 0.5238"}
            else:
                entry["ats"]["interval_95"] = {"state": "unavailable", "reason": "no decided bets"}
        # probability
        if mn == "market":
            entry["probability"] = {"state": "unavailable", "reason":
                "spread_only_no_moneyline: a market win probability needs a recorded moneyline; "
                "a model-derived conversion of the spread is deliberately not presented as the market's"}
            models[mn] = entry
            continue
        if mn == "zero":
            probs = [0.5] * n
            fit_info = {"train_n": None, "scale": None, "note": "constant 0.5, no fit"}
            ok = True
        else:
            tp = train_pairs[mn]
            ok = len(tp) >= MIN_TRAIN_PROB
            if ok:
                s, ll = fit_scale(tp)
                probs = [_sigmoid(preds[g.id][mn] / s) for g, _ in elig]
                fit_info = {"train_n": len(tp), "scale": s, "train_logloss": _r(ll),
                            "basis": "later training block with hyperparameters frozen before the block",
                            "method": "logistic p=1/(1+exp(-pred/scale)); scale from as-of train predictions only, "
                                      "then frozen for test"}
        if ok:
            wins = [1 if m > 0 else 0 for _, m in elig]
            bins, ece = calibration(probs, wins)
            entry["probability"] = {"state": "ok", "fit": fit_info,
                                    "brier": _r(sum((p - w) ** 2 for p, w in zip(probs, wins)) / n),
                                    "calibration": bins, "ece": _r(ece)}
        else:
            entry["probability"] = {"state": "unavailable",
                                    "reason": f"only {len(tp)} train predictions (< {MIN_TRAIN_PROB}) to fit win probabilities"}
        models[mn] = entry
    ok_models = [mn for mn in MODELS if models[mn]["state"] == "ok"]
    paired = {}
    for ref in ("zero", "market"):
        if ref not in ok_models:
            continue
        for mn in ok_models:
            if mn == ref:
                continue
            d = [abs(preds[g.id][mn] - m) - abs(preds[g.id][ref] - m) for g, m in elig]
            n = len(d)
            paired[f"{mn}_vs_{ref}"] = {
                "n": n, "mae_diff": _r(sum(d) / n), "reading": "negative = model closer than reference",
                "model_better": sum(1 for x in d if x < -1e-12), "model_worse": sum(1 for x in d if x > 1e-12),
                "tied": sum(1 for x in d if abs(x) <= 1e-12),
                "mae_diff_interval_95": bootstrap_mean_ci(d, norm["seed"], f"{mn}_vs_{ref}")}
    segments = {}
    if elig:
        dims = {"site": {}, "history_games_min_team": {}}
        if market_ok:
            dims["abs_close_line"] = {}
        for g, m in elig:
            kn = _known(games, g.tip)
            hist = min(sum(1 for gg, _ in kn if t in (gg.home, gg.away)) for t in (g.home, g.away))
            dims["site"][g.id] = "neutral" if g.neutral else "home"
            dims["history_games_min_team"][g.id] = "0-2" if hist < 3 else ("3-9" if hist < 10 else "10+")
            if market_ok:
                a = abs(preds[g.id]["market"])
                dims["abs_close_line"][g.id] = "<5" if a < 5 else ("5-<10" if a < 10 else ">=10")
        by_id = {g.id: m for g, m in elig}
        for dim, assign in dims.items():
            segs = {}
            for lab in sorted(set(assign.values())):
                sid = [i for i in sorted(assign) if assign[i] == lab]
                s = {"n": len(sid)}
                if len(sid) < MIN_SEGMENT_N:
                    s["state"] = "insufficient_n"
                else:
                    s["state"] = "ok"
                    s["mae"] = {mn: _r(sum(abs(preds[i][mn] - by_id[i]) for i in sid) / len(sid)) for mn in ok_models}
                segs[lab] = s
            segments[dim] = segs
    return {
        "schema": "market-eval-report/1", "data_label": norm["label"],
        "measurement_note": "All figures are measured on the supplied input only; they are not estimates of "
                            "real-world performance unless data_label is 'real' and rights/timing were verified upstream.",
        "split": {"train_seasons": norm["train"], "test_seasons": norm["test"],
                  "freeze_utc": doc["split"]["freeze_utc"], "scored_as_of_utc": doc["split"]["scored_as_of_utc"],
                  "close_window_minutes": window, "market_source": src},
        "params": params,
        "eligible": {"n": len(ids), "game_ids": ids, "game_ids_digest": digest,
                     "rule": "test-season games with an outcome before scored_as_of_utc, plus a qualified close line "
                             "when any candidate has one, plus an incumbent forecast when any candidate has one"},
        "exclusions": excl, "models": models, "paired": paired, "segments": segments,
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

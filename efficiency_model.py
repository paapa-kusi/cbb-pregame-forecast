"""Opponent-adjusted, tempo-aware margin and total forecasts from final scores.

Inputs are only what a live feed has: season, day ordinal, home and away team
IDs, a neutral flag and final scores of strictly earlier games. Only day
differences inside one season are used, so `day` may be any ordinal (Kaggle
DayNum or a calendar ordinal) as long as it is consistent within a season.

For each target day the model solves two weighted ridge regressions over the
current season's earlier games:

* total: game total on team scoring ratings plus an intercept;
* margin: home-minus-away margin, capped at `cap` and rescaled by
  (league total / game total) ** `tempo_alpha`, on team net ratings, a
  home-court column and (optionally) rest-day columns. The forecast margin is
  scaled back by (predicted pairing total / league total) ** `tempo_alpha`,
  so fast pairings get wider margins.

Game weights decay as exp(-age / `tau`) days (tau <= 0: no decay). Team
ratings are shrunk with precision `lam` toward a prior from the last two
seasons' end-of-season ratings (`carry1`, `carry2`, centred each season);
teams absent last season get prior mean `newcomer` and precision `lam_new`.
The prior chain is cut `lookback` seasons back, so older history is ignored.
With `conf_carry` > 0 the prior is also pulled toward the mean of the team's
conference last season, where conferences are inferred from that season's
schedule (`schedule_clusters`; no conference table is needed). The prior's
pseudo-game ages on its own clock `prior_decay_tau` when set.
Win probability is Normal(margin, sigma), with sigma inflated early in a
team's season. When `median_map` is set, the returned margin is a fitted
monotone map of the ridge margin toward the conditional median (the
absolute-error optimum); the win probability keeps the unmapped margin.
`fit_predict` serves both the walk-forward backtest and live.
"""

from dataclasses import dataclass
import json
from math import erf, sqrt
from pathlib import Path

import numpy as np

PARAMS_PATH = Path(__file__).with_name("model_params.json")
_REST_CAP = 4


@dataclass(frozen=True)
class Forecast:
    margin: float  # home minus away, points
    total: float
    win_prob_home: float


def load_params(league: str, path: Path = PARAMS_PATH) -> dict:
    return json.loads(Path(path).read_text())[league]["params"]


class GameTable:
    """Completed games as arrays sorted by (season, day, home, away).

    `possessions` (game possessions, NaN if unknown) is optional and only used
    by the ablation flag `params["possessions"]`; live inputs never have it.
    """

    _COLS = ("season", "day", "home", "away", "neutral", "home_score", "away_score",
             "possessions", "margin", "total", "rest_h", "rest_a")

    def __init__(self, season, day, home, away, neutral, home_score, away_score, possessions=None):
        season, day, home, away = (np.asarray(c, np.int64).reshape(-1) for c in (season, day, home, away))
        order = np.lexsort((away, home, day, season))
        self.season, self.day, self.home, self.away = season[order], day[order], home[order], away[order]
        self.neutral = np.asarray(neutral, bool).reshape(-1)[order]
        self.home_score = np.asarray(home_score, np.float64).reshape(-1)[order]
        self.away_score = np.asarray(away_score, np.float64).reshape(-1)[order]
        self.possessions = (np.full(len(order), np.nan) if possessions is None
                            else np.asarray(possessions, np.float64)[order])
        if np.any(self.home == self.away):
            raise ValueError("a team cannot play itself")
        key = np.stack([self.season, self.day, np.minimum(self.home, self.away),
                        np.maximum(self.home, self.away)], 1)
        if len(key) > 1 and np.any(np.all(key[1:] == key[:-1], 1)):
            raise ValueError("duplicate game")
        self.margin = self.home_score - self.away_score
        self.total = self.home_score + self.away_score
        self.rest_h, self.rest_a = _rest_days(self.season, self.day, self.home, self.away)

    def __len__(self):
        return len(self.season)

    @classmethod
    def from_dicts(cls, games):
        rows = [(g["season"], g["day"], g["home"], g["away"], bool(g["neutral"]),
                 g["home_score"], g["away_score"]) for g in games]
        return cls(*(zip(*rows) if rows else ([],) * 7))

    def slice(self, start, stop):
        """Games [start, stop) in sorted order, sharing the arrays (no copies)."""
        out = object.__new__(GameTable)
        for name in self._COLS:
            setattr(out, name, getattr(self, name)[start:stop])
        return out

    def season_bounds(self, season):
        return (int(np.searchsorted(self.season, season, "left")),
                int(np.searchsorted(self.season, season, "right")))


def _rest_days(season, day, home, away):
    """Days since each side's previous game in the same season (0 = none earlier)."""
    n = len(season)
    team = np.concatenate([home, away])
    s = np.concatenate([season, season])
    d = np.concatenate([day, day])
    order = np.lexsort((d, team, s))
    gap = np.zeros(2 * n, dtype=np.int64)
    same = (team[order][1:] == team[order][:-1]) & (s[order][1:] == s[order][:-1])
    gap[order[1:]] = np.where(same, d[order][1:] - d[order][:-1], 0)
    return gap[:n], gap[n:]


def _rest_features(rest_h, rest_a):
    """[capped rest-day difference, back-to-back difference]; no earlier game counts as rested."""
    def side(r):
        r = np.where(r <= 0, _REST_CAP, np.minimum(r, _REST_CAP)).astype(np.float64)
        return r, (r <= 1).astype(np.float64)
    h_days, h_b2b = side(rest_h)
    a_days, a_b2b = side(rest_a)
    return np.column_stack([h_days - a_days, h_b2b - a_b2b])


def _normal_cdf(x):
    return np.array([0.5 * (1.0 + erf(v / sqrt(2.0))) for v in np.asarray(x, float)])


def _cg(A, b, tol=1e-11, max_iter=1000):
    """Jacobi-preconditioned conjugate gradient for the SPD ridge system (deterministic)."""
    d = np.diag(A).copy()
    x = b / d
    r = b - A @ x
    z = r / d
    p = z.copy()
    rz = r @ z
    limit = tol * np.sqrt(b @ b)
    for _ in range(max_iter):
        if np.sqrt(r @ r) <= limit:
            break
        Ap = A @ p
        step = rz / (p @ Ap)
        x += step * p
        r -= step * Ap
        z = r / d
        rz_next = r @ z
        p = z + (rz_next / rz) * p
        rz = rz_next
    return x


def _ridge(n, team_cols, glob, y, w, prior_mean, prior_prec, glob_mean, glob_prec):
    """min sum w (y - x.beta)^2 + sum prec (beta - mean)^2.

    x has an entry `sign` (scalar or per-row array) at each (index array, sign)
    in team_cols, followed by dense columns glob.
    """
    k = glob.shape[1]
    dim = n + k
    rows = np.concatenate([ri for ri, _ in team_cols])
    m = len(team_cols)
    ws = np.tile(w, m) * np.concatenate([np.broadcast_to(si, ri.shape) for ri, si in team_cols])
    b = np.bincount(rows, weights=ws * np.tile(y, m), minlength=dim).astype(np.float64)
    pair_i = np.concatenate([ri for ri, _ in team_cols for _ in team_cols])
    pair_j = np.concatenate([rj for _ in team_cols for rj, _ in team_cols])
    pair_w = np.concatenate([si * sj * w for _, si in team_cols for _, sj in team_cols])
    A = np.bincount(pair_i * dim + pair_j, weights=pair_w, minlength=dim * dim).astype(np.float64)
    A = A.reshape(dim, dim)
    for c in range(k):
        col = np.bincount(rows, weights=ws * np.tile(glob[:, c], m), minlength=dim)
        A[:, n + c] += col
        A[n + c, :] += col
    gw = glob * w[:, None]
    A[n:, n:] += gw.T @ glob
    b[n:] += gw.T @ y
    prec = np.concatenate([prior_prec, glob_prec])
    A[np.diag_indices(dim)] += prec
    b += prec * np.concatenate([prior_mean, glob_mean])
    return _cg(A, b)


@dataclass(frozen=True)
class _Fit:
    ids: np.ndarray     # sorted team IDs rated
    net: np.ndarray     # margin ratings
    score: np.ndarray   # total (scoring) ratings
    home: float
    rest: np.ndarray
    intercept: float    # league mean game total
    played: np.ndarray  # games played to date
    team_home: np.ndarray  # per-team home-court deviation (zeros when disabled)


def _solve(t: GameTable, lo, hi, cutoff, extra_ids, prior, params) -> _Fit:
    """Ratings from games t[lo:hi] (one season) for a forecast at day `cutoff`."""
    home_ids, away_ids = t.home[lo:hi], t.away[lo:hi]
    ids = np.unique(np.concatenate([home_ids, away_ids, extra_ids]))
    n = len(ids)
    h, a = np.searchsorted(ids, home_ids), np.searchsorted(ids, away_ids)
    net_mean, score_mean, known, home0, rest0, icpt0, team_home0 = prior(ids)
    tau = params["tau"]
    w = np.exp(-(cutoff - t.day[lo:hi]) / tau) if tau > 0 else np.ones(hi - lo)
    lam = np.where(known, params["lam"], params["lam_new"])
    if tau > 0 and params.get("decay_prior") and hi > lo:
        # The prior ages like a pseudo-game played on the season's first day,
        # optionally on its own (slower) clock `prior_decay_tau`.
        lam = lam * np.exp(-(cutoff - t.day[lo]) / (params.get("prior_decay_tau") or tau))

    total = t.total[lo:hi]
    alpha = params["tempo_alpha"]
    if params.get("possessions"):
        # Ablation only (never shipped): the "total" ridge models game possessions
        # (box-score estimate; imputed from points where missing) and margins are
        # normalised per possession, i.e. tempo_alpha = 1 with pace in place of points.
        poss = t.possessions[lo:hi]
        ratio = np.nanmean(poss / total) if np.any(~np.isnan(poss)) else 0.7
        total = np.where(np.isnan(poss), total * ratio, poss)
        alpha = 1.0
    sol = _ridge(n, [(h, 1.0), (a, 1.0)], np.ones((hi - lo, 1)), total, w,
                 score_mean, lam * params["total_lam_mult"], np.array([icpt0]), np.array([1e-3]))
    score, intercept = sol[:n], float(sol[n])

    y = np.clip(t.margin[lo:hi], -params["cap"], params["cap"])
    if alpha:
        y = y * (intercept / np.maximum(total, 1.0)) ** alpha
    glob = [(~t.neutral[lo:hi]).astype(np.float64)[:, None]]
    glob_mean = [np.array([home0])]
    if params["rest"]:
        glob.append(_rest_features(t.rest_h[lo:hi], t.rest_a[lo:hi]))
        glob_mean.append(np.asarray(rest0, np.float64))
    glob_mean = np.concatenate(glob_mean)
    glob = np.hstack(glob)
    cols = [(h, 1.0), (a, -1.0)]
    gprec = np.full(len(glob_mean), params["lam_global"])
    n_team = n
    if params.get("lam_team_home", 0) > 0:
        # Per-team home-court deviations, shrunk hard toward last season's value.
        cols.append((n + h, (~t.neutral[lo:hi]).astype(np.float64)))
        net_mean = np.concatenate([net_mean, team_home0])
        lam = np.concatenate([lam, np.full(n, params["lam_team_home"])])
        n_team = 2 * n
    sol = _ridge(n_team, cols, glob, y, w, net_mean, lam, glob_mean, gprec)
    rest = sol[n_team + 1:n_team + 3] if params["rest"] else np.asarray(rest0, np.float64)
    played = np.bincount(np.concatenate([h, a]), minlength=n)
    team_home = sol[n:2 * n] if n_team > n else np.zeros(n)
    return _Fit(ids, sol[:n], score, float(sol[n_team]), rest, intercept, played, team_home)


def _end_of_season(t, season, params, cache, depth) -> _Fit:
    key = (season, depth)
    if key not in cache:
        lo, hi = t.season_bounds(season)
        prior = _prior_fn(t, season, params, cache, depth)
        cache[key] = _solve(t, lo, hi, int(t.day[hi - 1]) + 1, np.empty(0, np.int64), prior, params)
    return cache[key]


def _lookup(fit: _Fit, values, ids):
    """Centred values of `fit` for `ids`; NaN where the team was not rated."""
    pos = np.minimum(np.searchsorted(fit.ids, ids), len(fit.ids) - 1)
    found = fit.ids[pos] == ids
    return np.where(found, values[pos] - values.mean(), np.nan)


def _prior_fn(t, season, params, cache, depth):
    """Returns ids -> (net_mean, score_mean, known, home, rest, intercept) for `season`."""
    def has(s):
        lo, hi = t.season_bounds(s)
        return hi > lo

    if depth <= 0 or not has(season - 1):
        def empty(ids):
            n = len(ids)
            return (np.full(n, params["newcomer"]), np.zeros(n), np.zeros(n, bool),
                    params["home0"], np.zeros(2), params["total0"], np.zeros(n))
        return empty
    p1 = _end_of_season(t, season - 1, params, cache, depth - 1)
    conf_carry = params.get("conf_carry", 0.0)
    clusters = None
    if conf_carry:
        key = ("clusters", season - 1)
        if key not in cache:
            cache[key] = schedule_clusters(t, season - 1)
        clusters = cache[key]
    p2 = _end_of_season(t, season - 2, params, cache, depth - 2) if depth >= 2 and has(season - 2) else None
    c3 = params.get("carry3", 0.0)
    p3 = _end_of_season(t, season - 3, params, cache, depth - 3) if c3 and depth >= 3 and has(season - 3) else None

    def prior(ids):
        n1, s1 = _lookup(p1, p1.net, ids), _lookup(p1, p1.score, ids)
        known = ~np.isnan(n1)
        n2 = n1 if p2 is None else _lookup(p2, p2.net, ids)
        n2 = np.where(np.isnan(n2), n1, n2)
        net = params["carry1"] * n1 + params["carry2"] * n2
        if c3:
            n3 = n2 if p3 is None else _lookup(p3, p3.net, ids)
            net = net + c3 * np.where(np.isnan(n3), n2, n3)
        if conf_carry:
            # Regress toward the mean of last season's inferred conference.
            lab = np.array([clusters.get(x, -1) for x in ids.tolist()], np.int64)
            member = (lab >= 0) & known
            k = np.maximum(lab, 0)
            sums = np.bincount(k, weights=np.where(member, n1, 0.0))
            counts = np.bincount(k, weights=member.astype(np.float64))
            conf_mean = sums / np.maximum(counts, 1.0)
            net = np.where(member, (1 - conf_carry) * net + conf_carry * conf_mean[k], net)
        net = np.where(known, net, params["newcomer"])
        score = np.where(known, params["total_carry"] * s1, 0.0)
        team_home = np.nan_to_num(_lookup(p1, p1.team_home, ids)) * params.get("team_home_carry", 1.0)
        return net, score, known, p1.home, p1.rest, p1.intercept, team_home
    return prior


def schedule_clusters(t: GameTable, season) -> dict:
    """Conferences inferred from one season's schedule: team ID -> cluster index.

    Two teams are linked when they met at both home courts that season (a
    conference home-and-away) and share at least one other such partner, which
    drops most one-off non-conference home-and-home series. Clusters are the
    connected components; teams with no link are left out. Uses only scores-feed
    fields (home, away, neutral) of `season`, so live and backtest agree.
    """
    lo, hi = t.season_bounds(season)
    keep = np.flatnonzero(~t.neutral[lo:hi]) + lo
    venues = {}
    for h, a in zip(t.home[keep].tolist(), t.away[keep].tolist()):
        venues.setdefault((min(h, a), max(h, a)), set()).add(h)
    pairs = [k for k, v in venues.items() if len(v) == 2]
    partners = {}
    for x, y in pairs:
        partners.setdefault(x, set()).add(y)
        partners.setdefault(y, set()).add(x)
    parent = {}

    def find(x):
        while parent.get(x, x) != x:
            x = parent[x]
        return x

    for x, y in sorted(pairs):
        if partners[x] & partners[y]:
            rx, ry = find(x), find(y)
            if rx != ry:
                parent[max(rx, ry)] = min(rx, ry)
    linked = sorted({x for x, y in pairs if partners[x] & partners[y]}
                    | {y for x, y in pairs if partners[x] & partners[y]})
    roots = sorted({find(x) for x in linked})
    index = {r: i for i, r in enumerate(roots)}
    return {x: index[find(x)] for x in linked}


MAP_KNOTS = (3.0, 6.0, 10.0, 15.0, 20.0, 30.0)


def median_map_features(margin):
    """Basis for the post-hoc median map: margin, tanh(margin), and hinges at MAP_KNOTS."""
    m = np.asarray(margin, np.float64)
    s, am = np.sign(m), np.abs(m)
    return np.column_stack([m, np.tanh(m)] + [s * np.maximum(am - k, 0.0) for k in MAP_KNOTS])


def _sigma(params, played_h, played_a):
    g = np.minimum(played_h, played_a).astype(np.float64)
    return params["sigma"] * (1.0 + params["sigma_early"] * np.exp(-g / params["sigma_games"]))


def forecast_table(t: GameTable, targets: dict, params: dict, cache=None):
    """Array form of fit_predict for one target day.

    t holds completed games, all before the target day. targets has arrays
    season, day (one value each), home, away, neutral. Returns arrays
    (margin, total, win_prob_home). `cache` may be a dict shared across calls
    whose tables agree on every completed earlier season (walk-forward
    prefixes of one table); it memoises end-of-season fits only.
    """
    season, day = int(targets["season"][0]), int(targets["day"][0])
    if np.any(targets["season"] != season) or np.any(targets["day"] != day):
        raise ValueError("forecast_table takes one target day")
    if len(t) and (t.season[-1] > season or (t.season[-1] == season and t.day[-1] >= day)):
        raise ValueError("history must end before the target day")
    cache = {} if cache is None else cache
    th = np.asarray(targets["home"], np.int64)
    ta = np.asarray(targets["away"], np.int64)
    lo, hi = t.season_bounds(season)
    prior = _prior_fn(t, season, params, cache, params["lookback"])
    fit = _solve(t, lo, hi, day, np.concatenate([th, ta]), prior, params)
    ih, ia = np.searchsorted(fit.ids, th), np.searchsorted(fit.ids, ta)
    neutral = np.asarray(targets["neutral"], bool)

    total = fit.intercept + fit.score[ih] + fit.score[ia]
    margin = (params["margin_scale"] * (fit.net[ih] - fit.net[ia])
              + np.where(neutral, 0.0, fit.home + fit.team_home[ih]))
    if params["rest"]:
        last = {}
        for team, d in zip(np.concatenate([t.home[lo:hi], t.away[lo:hi]]).tolist(),
                           np.concatenate([t.day[lo:hi], t.day[lo:hi]]).tolist()):
            last[team] = max(d, last.get(team, d))
        rh = np.array([day - last.get(x, day) for x in th.tolist()], np.int64)
        ra = np.array([day - last.get(x, day) for x in ta.tolist()], np.int64)
        margin = margin + _rest_features(rh, ra) @ fit.rest
    alpha = 1.0 if params.get("possessions") else params["tempo_alpha"]
    if alpha:
        margin = margin * (np.maximum(total, 1.0) / fit.intercept) ** alpha
    prob = _normal_cdf(margin / _sigma(params, fit.played[ih], fit.played[ia]))
    if params.get("median_map"):
        # Point forecast for absolute error: the conditional median, mapped from the
        # ridge (mean) margin. The win probability keeps the unmapped margin.
        margin = median_map_features(margin) @ np.asarray(params["median_map"], np.float64)
    return margin, total, prob


def fit_predict(history, targets, params) -> list:
    """Forecast `targets` from completed `history` under frozen `params`.

    history: iterable of dicts {season, day, home, away, neutral, home_score,
    away_score}, all strictly before every target's (season, day).
    targets: list of dicts {season, day, home, away, neutral}.
    Returns one Forecast per target, in input order.
    """
    table = GameTable.from_dicts(history)
    out = [None] * len(targets)
    groups = {}
    for i, g in enumerate(targets):
        groups.setdefault((g["season"], g["day"]), []).append(i)
    cache = {}
    for (season, day), idx in sorted(groups.items()):
        tg = {"season": np.full(len(idx), season), "day": np.full(len(idx), day),
              "home": np.array([targets[i]["home"] for i in idx], np.int64),
              "away": np.array([targets[i]["away"] for i in idx], np.int64),
              "neutral": np.array([bool(targets[i]["neutral"]) for i in idx])}
        m, tot, p = forecast_table(table, tg, params, cache)
        for j, i in enumerate(idx):
            out[i] = Forecast(float(m[j]), float(tot[j]), float(p[j]))
    return out


def walk_forward(t: GameTable, is_target, params):
    """Day-ordered forecasts for games where is_target is True.

    Each target day sees only the prefix of games from strictly earlier days.
    Returns (margin, total, prob) arrays aligned to t, NaN for non-targets.
    """
    n = len(t)
    margin, total, prob = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    cache = {}
    new_day = (t.season[1:] != t.season[:-1]) | (t.day[1:] != t.day[:-1])
    starts = np.flatnonzero(np.r_[True, new_day])
    for a, b in zip(starts, np.r_[starts[1:], n]):
        sel = np.flatnonzero(is_target[a:b]) + a
        if len(sel):
            tg = {"season": t.season[sel], "day": t.day[sel], "home": t.home[sel],
                  "away": t.away[sel], "neutral": t.neutral[sel]}
            margin[sel], total[sel], prob[sel] = forecast_table(t.slice(0, a), tg, params, cache)
    return margin, total, prob

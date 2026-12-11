"""Walk-forward check of the shipped model on the live feed's own history (ESPN finals).

    python3 -B feed_walkforward.py --data DIR --seasons 2025 2026

Reads DIR/games-{M,W}.csv (what the nightly job caches), applies the live lock rules (both teams
need MIN_TEAM_GAMES earlier games) and the frozen model_params.json, and scores each target day
from strictly earlier days. Same `walk_forward` code as the Kaggle backtest, different feed.
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np

import efficiency_model as em
import live
from benchmarks.ncaa_ablations import FROZEN
from ncaa_walkforward import Game, _days, _elo_margins, _ordered


def elo_margin(table, league):
    """The frozen Elo baseline on the same feed, home-minus-away, aligned to the table's order."""
    games = [Game(int(table.season[i]), int(table.day[i]), min(int(table.home[i]), int(table.away[i])),
                  max(int(table.home[i]), int(table.away[i])),
                  0 if table.neutral[i] else (1 if table.home[i] < table.away[i] else -1),
                  int(table.home_score[i] if table.home[i] < table.away[i] else table.away_score[i]),
                  int(table.away_score[i] if table.home[i] < table.away[i] else table.home_score[i]), None, None)
             for i in range(len(table))]
    ordered = _ordered(games)
    params = FROZEN[league]
    by_key = {g.key: m for g, m in zip(ordered, _elo_margins(_days(ordered), params.elo_k, params.elo_carry))}
    out = np.empty(len(table))
    for i in range(len(table)):
        a_is_home = table.home[i] < table.away[i]
        key = (int(table.season[i]), int(table.day[i]), min(int(table.home[i]), int(table.away[i])),
               max(int(table.home[i]), int(table.away[i])))
        out[i] = by_key[key] if a_is_home else -by_key[key]
    return out


def evaluate(data, league, seasons, params):
    rows = live.refresh_games(data, league, live.date.today(), fetch_range=lambda *a: [])
    table = em.GameTable.from_dicts(rows)     # sorted by (season, day, home, away): index everything from it
    n = len(table)
    target = np.zeros(n, bool)
    counts, i = {}, 0
    while i < n:
        j = i
        while j < n and (table.season[j], table.day[j]) == (table.season[i], table.day[i]):
            j += 1
        for k in range(i, j):      # the live rule, using only games from strictly earlier days
            season = int(table.season[k])
            target[k] = season in seasons and all(
                live.rated(counts, int(team), season) for team in (table.home[k], table.away[k]))
        for k in range(i, j):
            for team in (int(table.home[k]), int(table.away[k])):
                key = (int(table.season[k]), team)
                counts[key] = counts.get(key, 0) + 1
        i = j
    margin, _, prob = em.walk_forward(table, target, params)
    actual = table.margin
    sel = target & ~np.isnan(margin)
    err = margin[sel] - actual[sel]
    won = (actual[sel] > 0).astype(float)
    gap = np.abs(err) - np.abs(elo_margin(table, league)[sel] - actual[sel])
    return {"elo_mae_same_games": round(float(np.abs(elo_margin(table, league)[sel] - actual[sel]).mean()), 3),
            "mae_minus_elo": round(float(gap.mean()), 3), "games": int(sel.sum()), "mae": round(float(np.abs(err).mean()), 3),
            "rmse": round(math.sqrt(float((err ** 2).mean())), 3),
            "brier": round(float(((prob[sel] - won) ** 2).mean()), 4),
            "win_accuracy": round(float(((margin[sel] > 0) == (actual[sel] > 0)).mean()), 4)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--seasons", type=int, nargs="+", required=True)
    parser.add_argument("--league", choices=live.LEAGUES, action="append", help="default: both")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=JSON",
                        help="ablation only: override a parameter, e.g. --set median_map=null")
    args = parser.parse_args()
    params = json.loads(em.PARAMS_PATH.read_text())
    out = {}
    for league in args.league or live.LEAGUES:
        chosen = dict(params[league]["params"])
        chosen.update({k: json.loads(v) for k, v in (item.split("=", 1) for item in args.set)})
        out[league] = evaluate(args.data, league, set(args.seasons), chosen)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

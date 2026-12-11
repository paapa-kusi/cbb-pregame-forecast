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


def evaluate(data, league, seasons, params):
    rows = sorted(live.refresh_games(data, league, live.date.today(), fetch_range=lambda *a: []),
                  key=lambda r: (r["day"], int(r["game"])))
    table = em.GameTable.from_dicts(rows)
    target = np.array([row["season"] in seasons for row in rows])
    # games played before each row's day, per team, in one pass
    count, played = {}, np.zeros((len(rows), 2), int)
    i = 0
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j]["day"] == rows[i]["day"]:
            played[j] = (count.get(rows[j]["home"], 0), count.get(rows[j]["away"], 0))
            j += 1
        for k in range(i, j):
            for team in (rows[k]["home"], rows[k]["away"]):
                count[team] = count.get(team, 0) + 1
        i = j
    target &= played.min(axis=1) >= live.MIN_TEAM_GAMES
    margin, _, prob = em.walk_forward(table, target, params)
    actual = np.array([r["home_score"] - r["away_score"] for r in rows], float)
    sel = target & ~np.isnan(margin)
    err = margin[sel] - actual[sel]
    won = (actual[sel] > 0).astype(float)
    return {"games": int(sel.sum()), "mae": round(float(np.abs(err).mean()), 3),
            "rmse": round(math.sqrt(float((err ** 2).mean())), 3),
            "brier": round(float(((prob[sel] - won) ** 2).mean()), 4),
            "win_accuracy": round(float(((margin[sel] > 0) == (actual[sel] > 0)).mean()), 4)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--seasons", type=int, nargs="+", required=True)
    args = parser.parse_args()
    params = json.loads(em.PARAMS_PATH.read_text())
    print(json.dumps({league: evaluate(args.data, league, set(args.seasons), params[league]["params"])
                      for league in live.LEAGUES}, indent=1))


if __name__ == "__main__":
    main()

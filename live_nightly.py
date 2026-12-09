"""Prepare one append-only checkpoint of DunkAPI forecast and score candidates."""

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import chain
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from benchmarks.ncaa_ablations import FROZEN
from live_referee import LEDGER, LEAGUES, event_key, rederive, timestamp
from live_source import fetch_games
from ncaa_walkforward import Game, _days, _elo_margins

EASTERN = ZoneInfo("America/New_York")
LOOKBACK_DAYS = 4
MIN_PUBLICATION_LEAD = timedelta(minutes=90)
SOURCE = "dunkapi_candidate"


def ledger_state(path):
    prior = path.read_bytes() if path.exists() else b""
    if prior and not prior.endswith(b"\n"):
        raise ValueError("incomplete ledger line")
    locks, settled = {}, set()
    for line in prior.splitlines():
        row = json.loads(line, parse_float=Decimal)
        key = event_key(row)
        if row["kind"] == "lock" and key not in locks:
            locks[key] = row
        elif row["kind"] == "settlement" and key in locks and key not in settled:
            settled.add(key)
        else:
            raise ValueError("invalid ledger event sequence")
    return prior, locks, settled


def utc_now():
    return datetime.now(timezone.utc)


def eastern_day(tip):
    return tip.astimezone(EASTERN).date()


def checked_games(rows, league, start, end):
    games = {}
    for row in rows:
        key = event_key(row)
        tip = timestamp(row["scheduled_tip"])
        if key[0] != league or key in games or not start <= eastern_day(tip) <= end:
            raise ValueError("source league, identity or Eastern date mismatch")
        games[key] = row, tip
    return games


def model_game(row, day, home_score, away_score):
    home, away = row["home"], row["away"]
    sign = 1 if home < away else -1
    score_a, score_b = (home_score, away_score) if sign == 1 else (away_score, home_score)
    season = day.year + int(day.month >= 7)
    return Game(season, day.toordinal(), min(home, away), max(home, away),
                0 if row["neutral"] else sign, score_a, score_b, None, None)


def history_and_targets(games, locks, observed):
    today = eastern_day(observed)
    history, targets = [], []
    for key, (row, tip) in sorted(games.items()):
        day = eastern_day(tip)
        if row["status"] == "final" and day < today:
            history.append(model_game(row, day, row["home_score"], row["away_score"]))
        elif row["status"] == "scheduled" and day == today and tip > observed + MIN_PUBLICATION_LEAD and key not in locks:
            targets.append((row, model_game(row, day, 0, 0)))
    return history, targets


def receipt(row, kind, observed, run_id):
    return {"kind": kind, "league": row["league"], "game": row["game"], "run_id": run_id,
            "recorded_at": observed.isoformat().replace("+00:00", "Z"), "source": SOURCE}


def forecasts(league, history, targets, observed, run_id):
    if not targets:
        return []
    # The score placeholders are confined to the terminal batch. Elo yields
    # every forecast for that date before applying any rating changes.
    ordered = sorted(history, key=lambda game: game.key)
    days = _days(chain(ordered, (game for _, game in targets)))
    params = FROZEN[league]
    margins = list(_elo_margins(days, params.elo_k, params.elo_carry))
    rows = []
    for (row, game), margin in zip(targets, margins[len(history):]):
        sign = 1 if row["home"] == game.team_a else -1
        rows.append({**receipt(row, "lock", observed, run_id),
                     "home": row["home"], "away": row["away"],
                     "scheduled_tip": row["scheduled_tip"], "elo": round(sign * margin, 6),
                     "home_edge": round(abs(game.a_home) * days[-1].home_edge, 6)})
    return rows


def candidate_settlement(lock, result, observed, run_id):
    final, tip = result
    scheduled = timestamp(lock["scheduled_tip"])
    recorded = timestamp(lock["recorded_at"])
    if final["status"] != "final" or not recorded < min(scheduled, tip):
        return None
    if observed <= max(scheduled, tip) or (lock["home"], lock["away"]) != (final["home"], final["away"]):
        return None
    elo, edge = rederive(lock, final)
    errors = tuple(float(error) for error in (elo, edge))
    if tuple(Decimal(str(error)) for error in errors) != (elo, edge):
        raise ValueError("paired errors cannot be represented exactly")
    return {**receipt(final, "settlement", observed, run_id),
            "elo_error": errors[0], "home_edge_error": errors[1]}


def league_checkpoint(league, games, locks, settled, observed, run_id):
    history, targets = history_and_targets(games, locks, observed)
    locked = forecasts(league, history, targets, observed, run_id)
    pending = {key for key in locks.keys() - settled if key[0] == league}
    paired = []
    for key in sorted(pending & games.keys()):
        row = candidate_settlement(locks[key], games[key], observed, run_id)
        if row is not None:
            paired.append(row)
    report = {"source_games": len(games), "prior_date_finals": len(history),
              "new_locks": len(locked), "new_candidate_pairs": len(paired),
              "other_status_games": sum(row["status"] not in ("scheduled", "final")
                                        for row, _ in games.values()),
              "pending_locks": len(pending) + len(locked) - len(paired)}
    return locked + paired, report


def append_checkpoint(path, prior, rows):
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as scratch:
        temporary = Path(scratch.name)
        try:
            scratch.write(prior)
            for row in rows:
                scratch.write((json.dumps(row, allow_nan=False, sort_keys=True) + "\n").encode())
            scratch.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def run(path, run_id, key, *, fetch=fetch_games, now=utc_now):
    if not run_id or path.is_symlink():
        raise ValueError("invalid run ID or ledger path")
    prior, locks, settled = ledger_state(path)
    today = eastern_day(now())
    start = today - timedelta(days=LOOKBACK_DAYS)
    batches = {league: fetch(key, league, start, today) for league in LEAGUES}
    observed = now()
    if eastern_day(observed) != today:
        raise ValueError("Eastern date changed during intake")
    rows, report = [], {}
    for league in LEAGUES:
        games = checked_games(batches[league], league, start, today)
        events, report[league] = league_checkpoint(league, games, locks, settled, observed, run_id)
        rows.extend(events)
    append_checkpoint(path, prior, rows)
    return {"evidence": SOURCE, "leagues": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, default=Path(LEDGER))
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    try:
        report = run(args.ledger, args.run_id, os.environ.get("DUNKAPI_API_KEY"))
    except (ArithmeticError, OSError, KeyError, RuntimeError, TypeError, ValueError):
        print("Nightly checkpoint withheld due to invalid or unavailable intake or ledger",
              file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

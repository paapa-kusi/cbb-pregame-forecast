"""Check committed live forecast receipts against independently collected finals."""
import argparse
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import subprocess
import sys

LEDGER = "docs/evidence/live/ledger.jsonl"
LEAGUES = ("M", "W")


def timestamp(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("expected UTC timestamp")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def amount(value):
    if type(value) not in (int, Decimal) or not Decimal(value).is_finite():
        raise ValueError("expected finite numeric margin")
    return Decimal(value)


def keyed(rows, field):
    output = {}
    for row in rows:
        key = row[field]
        if not isinstance(key, str) or not key or key in output:
            raise ValueError(f"invalid or duplicate {field}")
        output[key] = row
    return output


def git(*args):
    return subprocess.check_output(("git", *args), text=True).strip()


def history(ref):
    paths = git("log", "--first-parent", "--reverse", "--format=%H", ref, "--", LEDGER)
    previous = []
    for commit in paths.splitlines():
        lines = git("show", f"{commit}:{LEDGER}").splitlines()
        if lines[:len(previous)] != previous:
            raise ValueError("ledger history rewrote or removed existing rows")
        date = datetime.fromisoformat(git("show", "-s", "--format=%cI", commit))
        for line in lines[len(previous):]:
            yield commit, date, json.loads(line, parse_float=Decimal)
        previous = lines


def event_key(row):
    league, game = row["league"], row["game"]
    if league not in LEAGUES or not isinstance(game, str) or not game:
        raise ValueError("invalid game identity")
    return league, game


def publication(commit, committed, row, witnesses):
    witness = witnesses.get(commit)
    recorded = timestamp(row["recorded_at"])
    if recorded > committed:
        raise ValueError("receipt recorded after its commit")
    if witness is None:
        return None
    published = timestamp(witness["published_at"])
    if witness["event"] != "schedule" or witness["run_id"] != row["run_id"] or published < committed:
        raise ValueError("invalid independent publication witness")
    return published


def rederive(lock, final):
    if (lock["home"], lock["away"]) != (final["home"], final["away"]):
        raise ValueError("independent final does not match lock orientation")
    home, away = final["home_score"], final["away_score"]
    if any(type(score) is not int or score < 0 for score in (home, away)) or home == away:
        raise ValueError("invalid final score")
    return tuple(abs(amount(lock[model]) - (home - away)) for model in ("elo", "home_edge"))


def read_locks(rows, witnesses):
    locks, settlements = {}, {}
    for commit, date, row in rows:
        key = event_key(row)
        published = publication(commit, date, row, witnesses)
        if row["kind"] == "lock":
            scheduled = timestamp(row["scheduled_tip"])
            if key in locks or max(date, published or date) >= scheduled:
                raise ValueError("duplicate or late lock")
            locks[key] = row, published
        elif row["kind"] == "settlement":
            if key in settlements or key not in locks:
                raise ValueError("duplicate or unpaired settlement")
            settlements[key] = row, published
        else:
            raise ValueError("unknown ledger event")
    return locks, settlements


def score_pair(lock, settled, final):
    lock_row, lock_published = lock
    settle_row, settle_published = settled
    actual = timestamp(final["actual_tip"])
    if lock_published is None or settle_published is None:
        return None
    completed = timestamp(final["completed_at"])
    if not actual < completed <= timestamp(settle_row["recorded_at"]):
        raise ValueError("settlement preceded the independent final")
    expected = rederive(lock_row, final)
    if expected != tuple(amount(settle_row[field]) for field in ("elo_error", "home_edge_error")):
        raise ValueError("claimed errors disagree with independent final")
    return expected


def verify_actual_tips(locks, finals):
    for key, (_, published) in locks.items():
        final = finals.get(key)
        if final is not None and published is not None and published >= timestamp(final["actual_tip"]):
            raise ValueError("lock publication was at or after verified actual tip")


def evaluate(rows, witnesses, finals):
    locks, settlements = read_locks(rows, witnesses)
    finals_by_game = {event_key(row): row for row in finals}
    if len(finals_by_game) != len(finals):
        raise ValueError("duplicate independent finals")
    verify_actual_tips(locks, finals_by_game)
    errors = {league: [] for league in LEAGUES}
    for key, settled in settlements.items():
        if key in finals_by_game:
            pair = score_pair(locks[key], settled, finals_by_game[key])
            if pair is not None:
                errors[key[0]].append(pair)
    return {league: metrics(pairs) for league, pairs in errors.items()}


def metrics(pairs):
    if not pairs:
        return {"paired_n": 0, "elo_mae": None, "home_edge_mae": None}
    return {"paired_n": len(pairs),
            "elo_mae": str(sum(elo for elo, _ in pairs) / len(pairs)),
            "home_edge_mae": str(sum(edge for _, edge in pairs) / len(pairs))}


def load(path):
    return json.loads(path.read_text(), parse_float=Decimal) if path else []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--witnesses", type=Path)
    parser.add_argument("--finals", type=Path)
    args = parser.parse_args()
    try:
        output = evaluate(history(args.ref), keyed(load(args.witnesses), "commit"), load(args.finals))
    except (OSError, KeyError, TypeError, InvalidOperation, ValueError, subprocess.SubprocessError):
        print("Invalid live ledger or independent evidence", file=sys.stderr)
        return 2
    print(json.dumps(output, sort_keys=True))
    return 0 if all(row["paired_n"] for row in output.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())

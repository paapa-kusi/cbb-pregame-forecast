"""Check committed live forecast receipts against independently collected finals."""
import argparse
from collections import Counter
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
            if key in locks:
                raise ValueError("duplicate lock")
            locks[key] = row, published, date
        elif row["kind"] == "settlement":
            if key in settlements or key not in locks:
                raise ValueError("duplicate or unpaired settlement")
            settlements[key] = row, published
        else:
            raise ValueError("unknown ledger event")
    return locks, settlements


def lock_reason(lock, final):
    row, published, committed = lock
    if max(committed, published or committed) >= timestamp(row["scheduled_tip"]):
        return "late_scheduled_tip"
    if published is None:
        return "missing_lock_witness"
    if final is not None and published >= timestamp(final["actual_tip"]):
        return "late_actual_tip"
    return None


def compare_final(lock, settled, final):
    actual = timestamp(final["actual_tip"])
    completed = timestamp(final["completed_at"])
    if not actual < completed <= timestamp(settled["recorded_at"]):
        return "settlement_before_final", None
    try:
        expected = rederive(lock, final)
        claimed = tuple(amount(settled[field]) for field in ("elo_error", "home_edge_error"))
    except ValueError:
        return "invalid_final_or_pair", None
    if expected != claimed:
        return "revised_or_disputed_final", None
    return "verified", expected


def pair_outcome(lock, settled, final):
    reason = lock_reason(lock, final)
    if reason is not None:
        return reason, None
    if settled is None:
        return "pending_settlement", None
    settle_row, settle_published = settled
    if settle_published is None:
        return "missing_settlement_witness", None
    if final is None:
        return "missing_independent_final", None
    return compare_final(lock[0], settle_row, final)


def score_pair(lock, settled, final):
    try:
        return pair_outcome(lock, settled, final)
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return "invalid_game_evidence", None


def evaluate(rows, witnesses, finals):
    locks, settlements = read_locks(rows, witnesses)
    finals_by_game = {event_key(row): row for row in finals}
    if len(finals_by_game) != len(finals):
        raise ValueError("duplicate independent finals")
    return {league: league_metrics(league, locks, settlements, finals_by_game)
            for league in LEAGUES}


def league_metrics(league, locks, settlements, finals):
    keys = [key for key in locks if key[0] == league]
    results = [score_pair(locks[key], settlements.get(key), finals.get(key)) for key in keys]
    reasons = Counter(reason for reason, _ in results)
    pairs = [pair for _, pair in results if pair is not None]
    return {"locks": len(keys), "settlement_candidates": sum(key in settlements for key in keys),
            "independent_finals": sum(key in finals for key in keys), "status_counts": dict(reasons),
            "paired_n": len(pairs), "elo_recipe": "4-day cold-start Elo",
            "elo_mae": mean_error(pairs, 0), "home_edge_mae": mean_error(pairs, 1)}


def mean_error(pairs, index):
    return str(sum(pair[index] for pair in pairs) / len(pairs)) if pairs else None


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
    complete = all(row["paired_n"] and not row["status_counts"].get("missing_independent_final")
                   for row in output.values())
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())

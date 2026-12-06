"""Offline synthetic replay of a paired lock and later fixture adjudications."""

import argparse
from collections import defaultdict
from hashlib import sha256
from itertools import groupby
import json
import sqlite3
from statistics import mean
from urllib.parse import urlsplit

from observations import KEY, stamp, verify_url


MODE = "synthetic_fixture_replay"
CLOCK = "fixed local fixture UTC clock"
HISTORY_ISSUER = "fixture-history"
OFFICIAL_HOSTS = {"fixture-home-athletics": "home.example", "fixture-away-athletics": "away.example"}
HOSTS = OFFICIAL_HOSTS | {HISTORY_ISSUER: "history.example"}
EVENT_FIELDS = ("game", "home", "away", "neutral", "scheduled_tip_utc")
WINDOW = 5
STEP = 0.10
HOME_EDGE = 3.0  # Fixed synthetic context for both recipes.


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(document):
    return sha256(document.encode("utf-8")).hexdigest()


def event_fields(row):
    return {key: row[key] for key in EVENT_FIELDS}


def validate_event(event):
    for key in ("game", "home", "away"):
        if not isinstance(event[key], str) or not KEY.fullmatch(event[key]):
            raise ValueError("expected stable event and team IDs")
    if event["home"] == event["away"] or type(event["neutral"]) is not bool:
        raise ValueError("expected distinct teams and explicit site")
    stamp(event["scheduled_tip_utc"])


def validate_version(row):
    validate_event(row)
    for key in ("issuer", "version"):
        if not isinstance(row[key], str) or not KEY.fullmatch(row[key]):
            raise ValueError("expected stable issuer and version IDs")
    verify_url(row["url"])
    stamp(row["available_at"])
    fields = set(EVENT_FIELDS) | {"issuer", "version", "url", "available_at", "status"}
    if row["status"] == "final":
        fields |= {"home_points", "away_points", "completed_at", "actual_tip_utc"}
        scores = (row["home_points"], row["away_points"])
        if any(type(score) is not int or not 0 <= score <= 999 for score in scores) or scores[0] == scores[1]:
            raise ValueError("expected untied final scores")
        stamp(row["completed_at"])
        if row["actual_tip_utc"] is not None:
            stamp(row["actual_tip_utc"])
    elif row["status"] not in {"scheduled", "postponed", "cancelled"}:
        raise ValueError("unsupported evidence status")
    if set(row) != fields:
        raise ValueError("unexpected evidence fields")


def recognized(row, registry):
    return registry.get(row["issuer"]) == urlsplit(row["url"]).netloc.lower()


def snapshot(row):
    return {"version": row, "sha256": digest(canonical(row))}


def latest(rows, key):
    latest_clock = {}
    for row in rows:
        group = row[key]
        latest_clock[group] = max(row["available_at"], latest_clock.get(group, ""))
    return [row for row in rows if row["available_at"] == latest_clock[row[key]]]


def history_candidates(rows, cutoff_day):
    return [row for row in rows if row["status"] == "final"
            and row["issuer"] == HISTORY_ISSUER and recognized(row, HOSTS)
            and row["scheduled_tip_utc"][:10] < cutoff_day]


def eligible_history(rows, cutoff_day):
    registered = [row for row in rows if row["issuer"] == HISTORY_ISSUER and recognized(row, HOSTS)]
    current = latest(registered, "game")
    chosen = history_candidates(current, cutoff_day)
    invalid = len({row["game"] for row in chosen}) != len(chosen)
    invalid |= any(
        row["completed_at"] <= (row["actual_tip_utc"] or row["scheduled_tip_utc"])
        or row["completed_at"] > row["available_at"] for row in chosen
    )
    # A latest conflicting status for the same game and version clock is ambiguous too.
    ids = {row["game"] for row in chosen}
    invalid |= sum(row["game"] in ids for row in current) != len(chosen)
    return sorted(chosen, key=lambda row: (row["scheduled_tip_utc"], row["game"])), invalid


def features(event, history, *, home_edge=HOME_EDGE):
    margins = defaultdict(list)
    rating = defaultdict(float)
    for _, rows in groupby(history, key=lambda row: row["scheduled_tip_utc"][:10]):
        updates = defaultdict(float)
        for row in rows:
            home, away = row["home"], row["away"]
            margin = row["home_points"] - row["away_points"]
            expected = rating[home] - rating[away] + (0.0 if row["neutral"] else home_edge)
            step = STEP * (margin - expected)
            updates[home] += step
            updates[away] -= step
            margins[home].append((row["game"], margin))
            margins[away].append((row["game"], -margin))
        for team, step in updates.items():
            rating[team] += step

    teams = {}
    for team in (event["home"], event["away"]):
        recent = margins[team][-WINDOW:]
        enough = len(recent) == WINDOW
        teams[team] = {
            "eligible_games": len(margins[team]),
            "last_five": [{"game": game, "signed_margin": margin} for game, margin in recent],
            "last_five_mean": mean(margin for _, margin in recent) if enough else None,
            "rolling_rating": rating[team] if enough else None,
            "missing_reason": None if enough else "fewer_than_five_eligible_finals",
        }
    return teams


def lock_document(event, rows, locked_at):
    target = _official_event_versions(event, rows)
    cutoff_day = event["scheduled_tip_utc"][:10]
    history, ambiguous = eligible_history([row for row in rows if row["game"] != event["game"]], cutoff_day)
    teams = features(event, history) if not ambiguous else {
        team: {"eligible_games": None, "last_five": [], "last_five_mean": None,
               "rolling_rating": None, "missing_reason": "ambiguous_or_invalid_history"}
        for team in (event["home"], event["away"])
    }
    edge = 0.0 if event["neutral"] else HOME_EDGE
    predictions, reason = None, None
    if locked_at >= event["scheduled_tip_utc"]:
        reason = "at_or_after_scheduled_tip"
    elif any(row["status"] != "scheduled" or event_fields(row) != event for row in target):
        reason = "schedule_changed_or_early_final"
    elif not target:
        reason = "missing_schedule"
    elif ambiguous:
        reason = "ambiguous_or_invalid_history"
    elif any(team["missing_reason"] for team in teams.values()):
        reason = "sparse_history"
    else:
        home, away = teams[event["home"]], teams[event["away"]]
        predictions = {
            "incumbent": (home["last_five_mean"] - away["last_five_mean"]) / 2 + edge,
            "rolling": home["rolling_rating"] - away["rolling_rating"] + edge,
        }
    return {
        "mode": MODE, "clock": CLOCK, "event": event, "locked_at": locked_at,
        "status": "withheld" if reason else "locked", "reason": reason,
        "inputs": {"schedule": [snapshot(row) for row in target],
                   "history": [snapshot(row) for row in history]},
        "eligibility": {"availability": "strictly before lock", "utc_game_day_before": cutoff_day,
                        "minimum_finals_per_team": WINDOW,
                        "order": ["scheduled_tip_utc", "game"]},
        "models": {
            "incumbent": {"id": "last5-margin-plus-frozen-home-edge-v1", "window": WINDOW,
                          "recipe": "(home last-five mean - away last-five mean) / 2 + edge"},
            "rolling": {"id": "rolling-opponent-adjusted-signed-residual-v1", "step": STEP,
                        "initial_rating": 0.0, "recipe": "home rating - away rating + edge",
                        "update": "add step * (actual margin - estimate) to home, subtract from away",
                        "update_batch": "UTC game day"},
        },
        "edge_config": {"home": HOME_EDGE, "neutral": 0.0, "applied": edge},
        "teams": teams, "predictions": predictions,
    }


def _official_event_versions(event, rows):
    return [row for row in rows if row["game"] == event["game"] and recognized(row, OFFICIAL_HOSTS)]


def _finals(rows):
    return [row for row in rows if row["status"] == "final"]


def _event_change_reason(event, target, latest_target, finals):
    if any(event_fields(row) != event or row["status"] not in {"scheduled", "final"} for row in target):
        return "event_changed"
    final_issuers = {row["issuer"] for row in finals}
    if any(row["status"] != "final" and row["issuer"] in final_issuers for row in latest_target):
        return "final_status_revised"
    return None


def _history_revisions(event, frozen_history, rows, locked_at):
    historical_ids = {ref["version"]["game"] for ref in frozen_history}
    later_history = [row for row in rows if row["available_at"] >= locked_at
                     and row["issuer"] == HISTORY_ISSUER and recognized(row, HOSTS)
                     and row["game"] != event["game"]]
    return [row for row in later_history if row["game"] in historical_ids
            or history_candidates([row], event["scheduled_tip_utc"][:10])]


def _input_difference(inputs, other):
    return [ref for group in inputs for ref in inputs[group] if ref not in other[group]]


def _snapshot_changes(event, frozen, rows, locked_at):
    prior = [row for row in rows if row["available_at"] < locked_at]
    prior_inputs = lock_document(event, prior, locked_at)["inputs"]
    revisions = _history_revisions(event, frozen["history"], rows, locked_at)
    if prior_inputs == frozen and not revisions:
        return {}
    return {
        "snapshot_revisions": _input_difference(prior_inputs, frozen) + [snapshot(row) for row in revisions],
        "snapshot_removed": _input_difference(frozen, prior_inputs),
    }


def _confirmed_tip(current, issuer_count):
    tips = {row["actual_tip_utc"] for row in current}
    return next(iter(tips)) if issuer_count == 2 and len(tips) == 1 else None


def _early_final(row, scheduled_tip, completion_floor):
    return (row["available_at"] <= scheduled_tip
            or row["completed_at"] > row["available_at"]
            or row["completed_at"] <= max(completion_floor, row["actual_tip_utc"] or completion_floor))


def _final_reason(finals, locked_at, scheduled_tip, confirmed_tip):
    actual = {row["actual_tip_utc"] for row in finals} - {None}
    if any(tip <= locked_at for tip in actual):
        return "actual_tip_at_or_before_lock"
    completion_floor = confirmed_tip or scheduled_tip
    if any(_early_final(row, scheduled_tip, completion_floor) for row in finals):
        return "early_final"
    if len({(row["home_points"], row["away_points"]) for row in finals}) > 1 or len(actual) > 1:
        return "conflicting_finals"
    return None


def adjudicate(lock, rows):
    event = lock["event"]
    target = _official_event_versions(event, rows)
    latest_target = latest(target, "issuer")
    current = _finals(latest_target)
    result = {"official_finals": [snapshot(row) for row in current],
              "event_versions": [snapshot(row) for row in target], "actual_tip_utc": None}
    if lock["status"] == "withheld":
        return result | {"status": "withheld", "reason": lock["reason"]}

    finals = _finals(target)
    issuer_count = len({row["issuer"] for row in current})
    result["actual_tip_utc"] = _confirmed_tip(current, issuer_count)
    reason = _event_change_reason(event, target, latest_target, finals)
    if reason:
        return result | {"status": "pending", "reason": reason}
    changes = _snapshot_changes(event, lock["inputs"], rows, lock["locked_at"])
    if changes:
        return result | changes | {"status": "pending", "reason": "snapshot_revised"}
    reason = _final_reason(finals, lock["locked_at"], event["scheduled_tip_utc"], result["actual_tip_utc"])
    if reason:
        return result | {"status": "pending", "reason": reason}
    if issuer_count < 2:
        return result | {"status": "pending", "reason": "insufficient_official_issuers"}
    margin = current[0]["home_points"] - current[0]["away_points"]
    return result | {
        "status": "scored_fixture", "reason": None, "actual_margin": margin,
        "absolute_errors": {model: abs(margin - prediction)
                            for model, prediction in lock["predictions"].items()},
    }


class ReplayLedger:
    """Append-only fixture versions, locks and adjudications within one process."""

    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript("""
            CREATE TABLE replay_version (
                game TEXT, issuer TEXT, version TEXT, available_at TEXT,
                document TEXT NOT NULL, sha256 TEXT NOT NULL,
                PRIMARY KEY(game, issuer, version)
            );
            CREATE TABLE replay_receipt (
                kind TEXT, game TEXT, receipt_at TEXT,
                document TEXT NOT NULL, sha256 TEXT NOT NULL,
                PRIMARY KEY(kind, game, receipt_at)
            );
        """)
        for table in ("replay_version", "replay_receipt"):
            for action in ("UPDATE", "DELETE"):
                self.conn.execute(f"""
                    CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table}
                    BEGIN SELECT RAISE(ABORT, 'immutable replay evidence'); END
                """)
        # SQLite fires DELETE triggers on INSERT OR REPLACE only with this pragma.
        self.conn.execute("PRAGMA recursive_triggers=ON")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.conn.close()

    @staticmethod
    def checked(row):
        document, checksum = row
        if digest(document) != checksum:
            raise ValueError("receipt digest mismatch")
        return {"document": json.loads(document), "sha256": checksum}

    def ingest(self, versions):
        with self.conn:
            for row in versions:
                validate_version(row)
                document = canonical(row)
                params = (row["game"], row["issuer"], row["version"])
                existing = self.conn.execute("""
                    SELECT document, sha256 FROM replay_version
                    WHERE game=? AND issuer=? AND version=?
                """, params).fetchone()
                if existing:
                    if self.checked(existing)["document"] != row:
                        raise ValueError("version ID reused for changed evidence")
                else:
                    self.conn.execute("INSERT INTO replay_version VALUES (?,?,?,?,?,?)",
                                      (*params, row["available_at"], document, digest(document)))

    def versions_before(self, cutoff):
        rows = self.conn.execute("""
            SELECT document, sha256 FROM replay_version WHERE available_at < ?
            ORDER BY available_at, game, issuer, version
        """, (cutoff,))
        return [self.checked(row)["document"] for row in rows]

    def write(self, kind, game, key, value):
        document = canonical(value)
        checksum = digest(document)
        with self.conn:
            self.conn.execute("INSERT INTO replay_receipt VALUES (?,?,?,?,?)",
                              (kind, game, key, document, checksum))
        return {"document": json.loads(document), "sha256": checksum}

    def read(self, kind, game, key=""):
        row = self.conn.execute("""
            SELECT document, sha256 FROM replay_receipt WHERE kind=? AND game=? AND receipt_at=?
        """, (kind, game, key)).fetchone()
        if row is None:
            raise ValueError("missing replay receipt")
        return self.checked(row)

    def lock(self, event, locked_at):
        validate_event(event)
        stamp(locked_at)
        value = lock_document(event_fields(event), self.versions_before(locked_at), locked_at)
        return self.write("lock", event["game"], "", value)

    def settle(self, game, when):
        stamp(when)
        receipt = self.read("lock", game)
        lock = receipt["document"]
        latest_attempt = self.conn.execute("""
            SELECT max(receipt_at) FROM replay_receipt WHERE kind='settlement' AND game=?
        """, (game,)).fetchone()[0]
        if when <= max(lock["locked_at"], latest_attempt or ""):
            raise ValueError("adjudication clock must advance")
        result = adjudicate(lock, self.versions_before(when))
        if result["status"] == "scored_fixture":
            for row in self.conn.execute("""
                SELECT document, sha256 FROM replay_receipt
                WHERE kind='settlement' AND game=? ORDER BY receipt_at
            """, (game,)):
                previous = self.checked(row)
                if previous["document"]["status"] == "scored_fixture":
                    del result["absolute_errors"], result["actual_margin"]
                    result.update(status="already_scored", reason="unchanged_fixture_score",
                                  original_settlement_sha256=previous["sha256"])
                    break
        value = result | {
            "mode": MODE, "clock": CLOCK, "event": lock["event"], "adjudicated_at": when,
            "lock_sha256": receipt["sha256"], "actual_tip_scope": "matching current fixture issuer reports",
            "rule": "matching finals from two distinct registered fixture athletics issuers",
            "official_hosts": OFFICIAL_HOSTS,
        }
        return self.write("settlement", game, when, value)


def fixture():
    event = {"game": "synthetic-next", "home": "synthetic-a", "away": "synthetic-b",
             "neutral": True, "scheduled_tip_utc": "2026-12-06T19:00:00Z"}
    history = []
    for day in range(1, 6):
        date = f"2026-12-{day:02}"
        for side, score in (("home", 80), ("away", 66)):
            game = f"synthetic-{day}-{side}"
            history.append({
                "game": game, "home": event[side], "away": f"synthetic-{side}-opponent",
                "neutral": True, "scheduled_tip_utc": f"{date}T12:00:00Z",
                "completed_at": f"{date}T14:00:00Z", "actual_tip_utc": None,
                "issuer": HISTORY_ISSUER, "url": f"https://history.example/{game}",
                "version": "v1", "available_at": f"{date}T15:00:00Z",
                "status": "final", "home_points": score, "away_points": 70,
            })
    schedule = event | {
        "issuer": "fixture-home-athletics", "url": "https://home.example/schedule",
        "version": "schedule-v1", "available_at": "2026-12-06T12:00:00Z", "status": "scheduled",
    }
    finals = [event | {
        "issuer": issuer, "url": f"https://{host}/final", "version": "final-v1",
        "available_at": f"2026-12-06T21:{minute}:00Z", "status": "final",
        "completed_at": "2026-12-06T21:00:00Z", "actual_tip_utc": None,
        "home_points": 79, "away_points": 74,
    } for (issuer, host), minute in zip(OFFICIAL_HOSTS.items(), (10, 20))]
    return event, [*history, schedule], finals


def replay():
    event, inputs, finals = fixture()
    with ReplayLedger() as ledger, ReplayLedger() as sparse:
        ledger.ingest(inputs)
        lock = ledger.lock(event, "2026-12-06T18:00:00Z")
        ledger.ingest(finals)
        settlement = ledger.settle(event["game"], "2026-12-06T22:00:00Z")
        sparse.ingest(inputs[1:])
        withheld = sparse.lock(event, "2026-12-06T18:00:00Z")
    return {"mode": MODE, "lock": lock, "settlement": settlement, "withheld": withheld}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", required=True)
    parser.parse_args()
    print(canonical(replay()))

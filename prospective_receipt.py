"""Prospective paired locks using approved local evidence and the system UTC clock."""

import argparse
import collections
from collections import Counter, defaultdict, deque
from contextlib import closing
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from hashlib import sha256
import inspect
import io
import os
import itertools
from itertools import groupby
import json
from pathlib import Path
import sqlite3
import statistics
from statistics import mean
from types import FunctionType

from historical import EXPORTER, REQUIRED
from next_event_receipt import (STEP, WINDOW, canonical, digest, event_fields, features,
                                validate_event)
from observations import KEY, UTC, stamp
from prospective_finals import (APPROVED_OFFICIAL, check_policy, decision, load_official,
                                registered_sources)

ROOT = Path(__file__).resolve().parent
DB_NAME = "paired-prospective-dec06-dec23.sqlite"
MODE = "local_prospective_pair"
COHORT_ID = "cbbd-paired-2026-dec06-dec23-v1"
START = "2026-12-06T09:00:00Z"
END = "2026-12-24T00:00:00Z"
HORIZON = timedelta(hours=72)
HOME_EDGE = 9.374464
APP_ID = 0x504C7631
# Approve the execution plan and reference recipe together after an exact parity check.
APPROVED_FAST_PLAN_CONFIG_SHA256 = "c9e80d54112659ac70d2e1bf2cdb1535fa9aa8a319c11133fbbcf118d849bd91"
APPROVED_FAST_PLAN_SHA256 = "ff5bee799b2d6ce9aaa8330102cd25036301505942a0e60fc8bdc916f7c5771d"

# Register a new capture only after separately approving its provenance, actual observation
# time and local bytes. The first artifact alone determines the cohort denominator.
APPROVED = (
    (Path("cbbd-2027-browser-export-20261203.csv"),  # file name only; the operator supplies the directory
     "2026-12-03T08:55:43Z",
     "36bb953ecb686007c4fcd9a8daba41b2f19b1ef51da4f9a804670c899f045dd1"),
)

MODEL = {
    "eligibility": "confirmed tip and both conference labels as Division I proxy; at least five "
                   "finals per side; final observed in capture, with UTC tip day before lock and event day",
    "incumbent": {"id": "last5-margin-plus-frozen-home-edge-v1", "window": WINDOW,
                  "formula": "(home last-five mean - away last-five mean) / 2 + edge"},
    "rolling": {"id": "rolling-opponent-adjusted-signed-residual-v1", "step": STEP,
                "initial_rating": 0.0, "formula": "home rating - away rating + edge",
                "update": "UTC-day batch: home += 0.10 * (actual margin - expected margin), away -= same"},
    "edge": {"home": HOME_EDGE, "neutral": 0.0,
             "source": "Existing cohort's reported preseason CBBD season 2025 home-minus-away mean "
                       "from 2,099 non-neutral Division I proxy finals; exact constant supplied "
                       "in approved task and frozen without recalculation",
             "example": "Equal team form or ratings yield +9.374464 hosted and 0.0 neutral"},
}


@dataclass(frozen=True)
class Capture:
    observed_at: str
    sha256: str
    games: dict
    row_count: int

    def evidence(self):
        return {"source": EXPORTER, "observed_at": self.observed_at, "sha256": self.sha256,
                "source_rows": self.row_count,
                "freshness_expires_at": (stamp(self.observed_at) + HORIZON).strftime(UTC)}


def cbbd_tip(value):
    try:
        tip = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if "T" in value and tip.utcoffset() == timedelta(0) and tip.microsecond == 0:
            return tip.strftime(UTC)
    except (AttributeError, ValueError):
        pass
    return None


def normalized_cbbd(row):
    status = row["Status"]
    event = {
        "game": row["Id"], "home": row["HomeTeamId"], "away": row["AwayTeamId"],
        "neutral": row["NeutralSite"] == "true", "scheduled_tip_utc": cbbd_tip(row["StartDate"]),
        "status": status, "home_name": row["HomeTeam"].strip(), "away_name": row["AwayTeam"].strip(),
    }
    problem = None
    try:
        validate_event(event)
        if (not all(event[key].isascii() and event[key].isdecimal() for key in ("game", "home", "away"))
                or row["NeutralSite"] not in ("true", "false")
                or any(not event[key].isprintable() or len(event[key]) > 120
                       for key in ("home_name", "away_name"))):
            raise ValueError
        if row["StartTimeTbd"] != "false":
            problem = "tip_unconfirmed"
        elif not row["HomeConference"].strip() or not row["AwayConference"].strip():
            problem = "missing_conference_proxy"
        elif status == "scheduled" and any(row[key].strip() not in ("", "0")
                                           for key in ("HomePoints", "AwayPoints")):
            problem = "contradictory_event"
        elif status == "final":
            home, away = int(row["HomePoints"]), int(row["AwayPoints"])
            if home == away or any(not 0 <= score <= 999 for score in (home, away)):
                raise ValueError
            event.update(home_points=home, away_points=away)
    except (ValueError, TypeError):
        problem = "invalid_event_fields"
    return event | {"problem": problem, "regular": row["SeasonType"] == "regular",
                    "source_row_sha256": digest(canonical(row))}


def capture_dir(override=None):
    """Directory holding approved captures: --capture-dir, else CBB_CAPTURE_DIR, else ./private-data."""
    return Path(override or os.environ.get("CBB_CAPTURE_DIR") or ROOT / "private-data")


def load_capture(path, observed_at, expected_sha256, directory=None):
    stamp(observed_at)
    path = Path(path)
    if not path.is_absolute():
        if path.name != str(path):
            raise ValueError("approved capture must be a bare file name")
        path = capture_dir(directory) / path
    content = path.read_bytes()
    if sha256(content).hexdigest() != expected_sha256:
        raise ValueError("approved capture digest mismatch")
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
    keys = reader.fieldnames or []
    if not REQUIRED | {"HomeTeam", "AwayTeam", "SeasonType"} <= set(keys) or len(keys) != len(set(keys)):
        raise ValueError("unexpected approved capture schema")
    games = defaultdict(list)
    count = 0
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("invalid approved capture structure")
        item = normalized_cbbd(row)
        if item not in games[item["game"]]:
            games[item["game"]].append(item)
        count += 1
    if not count:
        raise ValueError("empty approved capture")
    return Capture(observed_at, expected_sha256, games, count)


def now_utc():
    return datetime.now(timezone.utc)


def check_fresh(capture, now):
    age = now - stamp(capture.observed_at)
    if not timedelta(0) < age < HORIZON:
        raise ValueError("capture must be strictly earlier and fresh for less than 72 hours")


@dataclass(frozen=True)
class CohortApproval:
    cohort_id: str
    start: str
    end: str
    policy: dict
    captures: tuple
    official: tuple

    def __post_init__(self):
        check_policy(self.policy)
        if (not KEY.fullmatch(self.cohort_id) or self.cohort_id == COHORT_ID
                or not self.captures or not stamp(END) <= stamp(self.start) < stamp(self.end)):
            raise ValueError("expected a distinct future cohort and window")


# Populate only after item-level approval of window, issuer and local artifact pins.
FUTURE_COHORT = None


def check_cohort(protocol, cohort):
    expected = (cohort.cohort_id, cohort.start, cohort.end) if cohort else (COHORT_ID, START, END)
    if (tuple(protocol[key] for key in ("cohort_id", "start_inclusive", "end_exclusive")) != expected
            or (cohort and protocol.get("official_policy") != cohort.policy)):
        raise ValueError("declaration differs from selected cohort")
    if cohort:
        _, observed, checksum = cohort.captures[0]
        declared = protocol["declaration_capture"]
        if (declared["observed_at"], declared["sha256"]) != (observed, checksum):
            raise ValueError("declaration differs from first approved capture")


def declare(capture, now, config_sha, official_policy=None, *, cohort=None):
    cohort_id, start, end = (cohort.cohort_id, cohort.start, cohort.end) if cohort else (COHORT_ID, START, END)
    if cohort:
        official_policy = cohort.policy
    if official_policy is not None:
        check_policy(official_policy)
    check_fresh(capture, now)
    if now >= stamp(start):
        raise ValueError("first declaration must be before the cohort opens")
    members = []
    exclusions = Counter()
    for versions in capture.games.values():
        in_scope = [row for row in versions if start <= (row["scheduled_tip_utc"] or "") < end]
        if not in_scope:
            continue
        row = in_scope[0]
        reason = ("contradictory_event" if len(versions) > 1 else row.get("problem"))
        reason = reason or ("non_regular_season" if not row.get("regular", True) else None)
        reason = reason or ("not_scheduled" if row["status"] != "scheduled" else None)
        if reason:
            exclusions[reason] += 1
        else:
            members.append(row)
    keys = Counter((frozenset((r["home"], r["away"])), r["scheduled_tip_utc"]) for r in members)
    unique = [r for r in members if keys[frozenset((r["home"], r["away"])), r["scheduled_tip_utc"]] == 1]
    if len(unique) != len(members):
        exclusions["duplicate_matchup_identity"] = len(members) - len(unique)
    if not unique:
        raise ValueError("no confirmed matchups in declaration window")
    unique.sort(key=lambda row: (row["scheduled_tip_utc"], row["game"]))
    days = (stamp(unique[-1]["scheduled_tip_utc"]) - stamp(unique[0]["scheduled_tip_utc"])).total_seconds() / 86400
    protocol = {"mode": MODE, "cohort_id": cohort_id, "declared_at": now.strftime(UTC),
            "start_inclusive": start, "end_exclusive": end, "target_locks": 50,
            "target_elapsed_days": 14, "members": unique, "slate_elapsed_days": days,
            "exclusions": dict(exclusions), "declaration_capture": capture.evidence(),
            "config_sha256": config_sha, "configuration": MODEL,
            "overlap": "separate declaration; never combine with earlier cohorts"}
    if official_policy is not None:
        protocol["official_policy"] = official_policy
    check_cohort(protocol, cohort)
    return protocol


def histories(capture, cutoff):
    prior = []
    ceiling = min(cutoff, stamp(capture.observed_at))
    for versions in capture.games.values():
        if len(versions) != 1:
            continue
        row = versions[0]
        if (row["status"] == "final" and not row.get("problem")
                and stamp(row["scheduled_tip_utc"]) < ceiling):
            prior.append(row)
    signatures = Counter(matchup(row) for row in prior)
    return sorted((row for row in prior if signatures[matchup(row)] == 1),
                  key=lambda row: (row["scheduled_tip_utc"], row["game"]))


def matchup(row):
    return frozenset((row["home"], row["away"])), row["scheduled_tip_utc"]


def evaluate(event, capture, now, history=None, identities=None):
    tip = stamp(event["scheduled_tip_utc"])
    if now >= tip:
        return "at_or_after_tip", None
    versions = capture.games.get(event["game"], [])
    if not versions:
        return "missing_schedule", None
    if (len(versions) != 1 or versions[0]["status"] != "scheduled"
            or versions[0].get("problem") or not versions[0].get("regular", True)
            or event_fields(versions[0]) != event_fields(event)):
        return "contradictory_event", None
    if identities is None:
        identities = schedule_identities(capture)
    if len(identities[matchup(event)]) != 1:
        return "contradictory_event", None
    if tip - now > HORIZON:
        return "outside_lock_window", None
    if history is None:
        history = histories(capture, now.replace(hour=0, minute=0, second=0, microsecond=0))
    edge = 0.0 if event["neutral"] else HOME_EDGE
    teams = features(event, history, home_edge=HOME_EDGE)
    if any(team["missing_reason"] for team in teams.values()):
        return "sparse_history", None
    home, away = teams[event["home"]], teams[event["away"]]
    predictions = {"incumbent": (home["last_five_mean"] - away["last_five_mean"]) / 2 + edge,
                   "rolling": home["rolling_rating"] - away["rolling_rating"] + edge}
    return "eligible", {"teams": teams, "edge": edge, "predictions": predictions,
                        "schedule_version": versions[0]}


class SnapshotFeatures:
    """Replay one ordered history, retaining ratings, counts and five margins per team."""

    def __init__(self, history):
        self.counts = Counter()
        self.recent = defaultdict(lambda: deque(maxlen=WINDOW))
        self.rating = defaultdict(float)
        for _, rows in groupby(history, key=lambda row: row["scheduled_tip_utc"][:10]):
            updates = defaultdict(float)
            for row in rows:
                home, away = row["home"], row["away"]
                margin = row["home_points"] - row["away_points"]
                expected = self.rating[home] - self.rating[away] + (0.0 if row["neutral"] else HOME_EDGE)
                step = STEP * (margin - expected)
                updates[home] += step
                updates[away] -= step
                self.counts[home] += 1
                self.counts[away] += 1
                self.recent[home].append((row["game"], margin))
                self.recent[away].append((row["game"], -margin))
            for team, step in updates.items():
                self.rating[team] += step

    def team(self, team):
        recent = self.recent.get(team, ())
        enough = len(recent) == WINDOW
        return {
            "eligible_games": self.counts[team],
            "last_five": [{"game": game, "signed_margin": margin} for game, margin in recent],
            "last_five_mean": mean(margin for _, margin in recent) if enough else None,
            "rolling_rating": self.rating[team] if enough else None,
            "missing_reason": None if enough else "fewer_than_five_eligible_finals",
        }


def evaluate_snapshot(event, capture, now, get_snapshot, identities):
    # The original evaluate and features remain callable for frozen recipe verification.
    tip = stamp(event["scheduled_tip_utc"])
    if now >= tip:
        return "at_or_after_tip", None
    versions = capture.games.get(event["game"], [])
    if not versions:
        return "missing_schedule", None
    if (len(versions) != 1 or versions[0]["status"] != "scheduled"
            or versions[0].get("problem") or not versions[0].get("regular", True)
            or event_fields(versions[0]) != event_fields(event)
            or len(identities[matchup(event)]) != 1):
        return "contradictory_event", None
    if tip - now > HORIZON:
        return "outside_lock_window", None
    snapshot = get_snapshot()
    if any(snapshot.counts[event[side]] < WINDOW for side in ("home", "away")):
        return "sparse_history", None
    teams = {event[side]: snapshot.team(event[side]) for side in ("home", "away")}
    home, away = teams[event["home"]], teams[event["away"]]
    edge = 0.0 if event["neutral"] else HOME_EDGE
    predictions = {"incumbent": (home["last_five_mean"] - away["last_five_mean"]) / 2 + edge,
                   "rolling": home["rolling_rating"] - away["rolling_rating"] + edge}
    return "eligible", {"teams": teams, "edge": edge, "predictions": predictions,
                        "schedule_version": versions[0]}


def schedule_identities(capture):
    identities = defaultdict(set)
    for game, versions in capture.games.items():
        for row in versions:
            identities[matchup(row)].add(game)
    return identities


TABLES = ("protocol", "batch", "frozen_lock", "official_batch", "settlement")
DDL = [
    "CREATE TABLE protocol (key TEXT PRIMARY KEY CHECK(key='protocol'), document TEXT NOT NULL, sha256 TEXT NOT NULL)",
    "CREATE TABLE batch (key TEXT PRIMARY KEY, document TEXT NOT NULL, sha256 TEXT NOT NULL)",
    "CREATE TABLE frozen_lock (key TEXT PRIMARY KEY, document TEXT NOT NULL, sha256 TEXT NOT NULL)",
    "CREATE TABLE official_batch (key TEXT PRIMARY KEY, document TEXT NOT NULL, sha256 TEXT NOT NULL)",
    "CREATE TABLE settlement (key TEXT PRIMARY KEY REFERENCES frozen_lock(key), document TEXT NOT NULL, sha256 TEXT NOT NULL)",
]
DDL += [f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
        f"BEGIN SELECT RAISE(ABORT, 'immutable prospective evidence'); END"
        for table in TABLES for action in ("UPDATE", "DELETE")]


def connect(path, *, read_only, create=True):
    mode = "ro" if read_only else ("rwc" if create else "rw")
    conn = sqlite3.connect(path.absolute().as_uri() + "?mode=" + mode,
                           uri=True, isolation_level=None, timeout=10)
    conn.execute("PRAGMA recursive_triggers=ON")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        if not read_only:
            conn.execute("BEGIN IMMEDIATE")
        objects = {row[0] for row in conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL")}
        app_id = conn.execute("PRAGMA application_id").fetchone()[0]
        if mode == "rwc" and not objects and app_id == 0:
            for statement in DDL:
                conn.execute(statement)
            conn.execute(f"PRAGMA application_id={APP_ID}")
        elif objects != set(DDL) or app_id != APP_ID:
            raise ValueError("unexpected prospective ledger schema")
        return conn
    except BaseException:
        conn.close()
        raise


def insert(conn, table, key, doc):
    document = canonical(doc)
    checksum = digest(document)
    conn.execute(f"INSERT INTO {table} VALUES (?,?,?)", (key, document, checksum))
    return checksum


def documents(conn, table):
    result = {}
    for key, document, checksum in conn.execute(f"SELECT * FROM {table} ORDER BY rowid"):
        if digest(document) != checksum:
            raise ValueError("stored evidence digest mismatch")
        result[key] = (json.loads(document), checksum)
    return result


def implementation():
    return {
        "recipe_sha256": digest("".join(inspect.getsource(fn) for fn in
                                       (normalized_cbbd, cbbd_tip, features, histories, matchup, evaluate,
                                        schedule_identities))),
        "implementation_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "shared_recipe_source_sha256": sha256((ROOT / "next_event_receipt.py").read_bytes()).hexdigest(),
    }


@lru_cache(maxsize=1)
def plan_source_sha256(snapshot_class, code, constants):
    return digest(canonical({
        "source": [inspect.getsource(item) for item in (snapshot_class, *code)],
        "constants": constants,
    }))


def fast_plan_sha256():
    try:
        # Audit the executing code objects. Function source inspection unwraps decorated callables.
        functions = (prepare, SnapshotFeatures.__init__, SnapshotFeatures.team, evaluate_snapshot,
                     histories, matchup, schedule_identities, event_fields, stamp,
                     Capture.evidence, canonical, digest, fast_plan_sha256, approved_fast_plan)
        if (any(type(fn) is not FunctionType for fn in functions)
                or type(SnapshotFeatures) is not type or SnapshotFeatures.__bases__ != (object,)
                or SnapshotFeatures.__new__ is not object.__new__
                or SnapshotFeatures.__getattribute__ is not object.__getattribute__
                or SnapshotFeatures.__setattr__ is not object.__setattr__
                or Counter is not collections.Counter or defaultdict is not collections.defaultdict
                or deque is not collections.deque or groupby is not itertools.groupby
                or mean is not statistics.mean):
            raise ValueError("unsupported prospective fast plan dependencies")
        constants = (HOME_EDGE, STEP, WINDOW, HORIZON.total_seconds(), UTC,
                     event_fields.__globals__["EVENT_FIELDS"], stamp.__globals__["UTC"])
        return plan_source_sha256(SnapshotFeatures, tuple(fn.__code__ for fn in functions), constants)
    except (AttributeError, KeyError, OSError, TypeError) as exc:
        raise ValueError("cannot inspect prospective fast plan") from exc


def approved_fast_plan(config_sha):
    if config_sha != APPROVED_FAST_PLAN_CONFIG_SHA256:
        raise ValueError("unapproved prospective recipe for the fast plan")
    plan_sha = fast_plan_sha256()
    if plan_sha != APPROVED_FAST_PLAN_SHA256:
        raise ValueError("unapproved prospective fast plan")
    return plan_sha


def second(clock):
    value = clock()
    if value.utcoffset() is None:
        raise ValueError("expected an aware system UTC clock")
    return value.astimezone(timezone.utc).replace(microsecond=0)


def model_digest(provenance):
    return digest(canonical(MODEL | {"recipe_sha256": provenance["recipe_sha256"]}))


def register(path, capture, *, clock=now_utc, official_policy=None, cohort=None):
    if cohort:
        official_policy = cohort.policy
    config_sha = model_digest(implementation())
    approved_fast_plan(config_sha)
    if official_policy is not None:
        check_policy(official_policy)
    with closing(connect(path, read_only=False)) as conn:
        now = second(clock)
        protocols = documents(conn, "protocol")
        if protocols:
            protocol, protocol_sha = protocols["protocol"]
            check_cohort(protocol, cohort)
            if (protocol["config_sha256"] != config_sha or protocol["declaration_capture"] != capture.evidence()
                    or protocol.get("official_policy") != official_policy):
                raise ValueError("inconsistent declaration")
        else:
            protocol = declare(capture, now, config_sha, official_policy, cohort=cohort)
            protocol_sha = insert(conn, "protocol", "protocol", protocol)
            before_commit = second(clock)
            check_fresh(capture, before_commit)
            if not now <= before_commit < stamp(protocol["start_inclusive"]):
                raise ValueError("declaration transaction crossed its clock bounds")
        conn.commit()
    result = {"mode": MODE, "cohort_id": protocol["cohort_id"], "declared_at": protocol["declared_at"],
              "declared": len(protocol["members"]), "config_sha256": config_sha,
              "protocol_sha256": protocol_sha, "capture": protocol["declaration_capture"]}
    if "official_policy" in protocol:
        result["official_policy"] = protocol["official_policy"]
    return result


def prepare(capture, now, protocol, protocol_sha, locks, prior_batches, provenance):
    plan_sha = approved_fast_plan(protocol["config_sha256"])
    if provenance:
        provenance = provenance | {"execution_plan_sha256": plan_sha}
    history = histories(capture, now.replace(hour=0, minute=0, second=0, microsecond=0))
    history_sha = digest(canonical(history))
    snapshot = None

    def get_snapshot():
        nonlocal snapshot
        if snapshot is None:
            snapshot = SnapshotFeatures(history)
        return snapshot

    assessments = {}
    additions = {}
    flagged = {game for batch, _ in prior_batches.values()
               for game, reason in batch["assessments"].items() if reason == "contradictory_event"}
    identities = schedule_identities(capture)
    for event in protocol["members"]:
        game = event["game"]
        if game in locks:
            reason = "already_locked"
        elif game in flagged:
            reason = "contradictory_event"
        else:
            reason, feature = evaluate_snapshot(event, capture, now, get_snapshot, identities)
            if feature:
                additions[game] = {
                    "mode": MODE, "cohort_id": COHORT_ID, "event": event_fields(event),
                    "home_name": event["home_name"], "away_name": event["away_name"],
                    "locked_at": now.strftime(UTC), "capture": capture.evidence(),
                    "protocol_sha256": protocol_sha, "config_sha256": protocol["config_sha256"],
                    "history_sha256": history_sha, "history_count": len(history),
                    "features_sha256": digest(canonical(feature)), "feature_evidence": feature,
                    "predictions": feature["predictions"], **provenance,
                }
        assessments[game] = reason
    return assessments, additions, history, history_sha


def public_summary(protocol, protocol_sha, batch, locks, settlements, *, dry_run=False, official=None):
    decisions = dict(Counter(batch["assessments"].values()))
    previous = len(locks)
    pending = {}
    policy = protocol.get("official_policy")
    if official:
        pending = {game: decision(doc, official.get(game, []), policy)[0] for game, (doc, _) in locks.items()}
    scored = [doc for game, (doc, _) in settlements.items() if not pending.get(game)]
    output = {"mode": "dry_run" if dry_run else MODE, "cohort_id": protocol["cohort_id"],
              "declared_at": protocol["declared_at"], "cohort_start": protocol["start_inclusive"],
              "cohort_end": protocol["end_exclusive"],
              "last_lock_batch_at": batch["recorded_at"], "capture": batch["capture"],
              "protocol_sha256": protocol_sha, "config_sha256": protocol["config_sha256"],
              "declared_slate_elapsed_days": protocol["slate_elapsed_days"],
              "target_locks": 50, "target_elapsed_days": 14, "declaration_exclusions": protocol["exclusions"],
              "counts": {"declared": len(protocol["members"]), "locked": previous,
                         "scored": len(scored), "pending": previous - len(scored)},
              "assessments": decisions, "receipt_set_sha256": digest(canonical(
                  {game: sha for game, (_, sha) in locks.items()}))}
    if official:
        output["pending_reasons"] = dict(Counter(reason for reason in pending.values() if reason))
        output["score_receipts"] = len(settlements)
    if policy is not None:
        output["official_policy"] = policy
    if scored:
        output["paired_mae"] = {
            model: mean(doc["absolute_errors"][model] for doc in scored)
            for model in scored[0]["absolute_errors"]
        }
    if locks:
        docs = [doc for doc, _ in locks.values()]
        tips = sorted(stamp(doc["event"]["scheduled_tip_utc"]) for doc in docs)
        span = (tips[-1] - tips[0]).total_seconds() / 86400
        output.update(locked_tip_elapsed_days=span, target_met=previous >= 50 and span >= 14)
        doc, checksum = next(iter(locks.values()))
        output["example"] = {
            "game": doc["event"]["game"], "home": doc["home_name"], "away": doc["away_name"],
            "scheduled_tip_utc": doc["event"]["scheduled_tip_utc"], "locked_at": doc["locked_at"],
            "predictions": doc["predictions"], "config_sha256": doc["config_sha256"],
            "capture_sha256": doc["capture"]["sha256"], "receipt_sha256": checksum,
            "features_sha256": doc["features_sha256"], "history_sha256": doc["history_sha256"],
            "implementation_sha256": doc["implementation_sha256"], "history_count": doc["history_count"],
        }
    else:
        output.update(locked_tip_elapsed_days=0, target_met=False)
    return output


def ledger_state(conn):
    protocol, protocol_sha = documents(conn, "protocol")["protocol"]
    batches = documents(conn, "batch")
    locks = documents(conn, "frozen_lock")
    settlements = documents(conn, "settlement")
    indexed = {}
    for batch, _ in batches.values():
        if digest(canonical(batch["history"])) != batch["history_sha256"]:
            raise ValueError("frozen history digest mismatch")
        for key, receipt_sha in batch["locks"].items():
            if key in indexed or key not in locks:
                raise ValueError("inconsistent frozen lock index")
            doc, actual_sha = locks[key]
            if (receipt_sha != actual_sha or doc["protocol_sha256"] != protocol_sha
                    or doc["cohort_id"] != protocol["cohort_id"]
                    or doc["config_sha256"] != protocol["config_sha256"]
                    or doc["capture"] != batch["capture"] or doc["history_sha256"] != batch["history_sha256"]
                    or doc["history_count"] != len(batch["history"])
                    or doc["locked_at"] != batch["recorded_at"]
                    or doc["predictions"] != doc["feature_evidence"]["predictions"]
                    or digest(canonical(doc["feature_evidence"])) != doc["features_sha256"]):
                raise ValueError("inconsistent frozen lock evidence")
            indexed[key] = receipt_sha
    if set(indexed) != set(locks):
        raise ValueError("unindexed lock evidence")
    return protocol, protocol_sha, batches, locks, settlements


class OfficialEvidence:
    def __init__(self, policy=None):
        self.policy = policy
        self.rows = defaultdict(list)
        self.registries = {}
        self.versions = defaultdict(list)

    def append(self, evidence):
        for game, registry in evidence["registry"].items():
            if game not in self.registries:
                registered_sources(registry) if self.policy is None else registered_sources(
                    registry, self.policy)
                self.registries[game] = registry
            elif self.registries[game] != registry:
                raise ValueError("official-source registration changed")
        touched = set()
        for row in evidence["rows"]:
            game = row["game"]
            touched.add(game)
            # Distinct payloads from the same issuer and timestamp remain in arrival order.
            versions = self.versions[game, row.get("source"), row.get("recorded_at")]
            if row not in versions:
                versions.append(row)
                self.rows[game].append(row)
        return touched


def settlement_document(lock, lock_sha, official_sha, rows, scored_at, policy=None):
    reason, margin = decision(lock, rows, policy)
    if reason is not None:
        return None
    return {"status": "scored", "lock_sha256": lock_sha, "scored_at": scored_at,
            "official_batch_sha256": official_sha,
            "official_evidence_sha256": digest(canonical(rows)), "actual_margin": margin,
            "absolute_errors": {model: abs(margin - prediction)
                                for model, prediction in lock["predictions"].items()}}


def validate_settlements(locks, settlements, official, policy=None):
    by_batch = defaultdict(list)
    for game, (doc, _) in settlements.items():
        by_batch[doc["official_batch_sha256"]].append((game, doc))
    evidence = OfficialEvidence(policy)
    for batch, batch_sha in official.values():
        touched = evidence.append(batch["evidence"])
        for game, doc in by_batch.pop(batch_sha, ()):
            if game not in touched or doc != settlement_document(
                *locks[game], batch_sha, evidence.rows[game], batch["ingested_at"], policy
            ):
                raise ValueError("inconsistent settlement evidence")
    if by_batch:
        raise ValueError("missing official batch for settlement evidence")
    return evidence


def summarize_stored(conn, state):
    official = validate_settlements(state[3], state[4], documents(conn, "official_batch"),
                                    state[0].get("official_policy"))
    return summarize(state, official.rows)


def summarize(state, official_rows):
    protocol, protocol_sha, batches, locks, settlements = state
    batch, _ = next(reversed(batches.values()), (None, None))
    if batch is None:
        batch = {"recorded_at": None, "capture": protocol["declaration_capture"],
                 "assessments": {event["game"]: "not_assessed" for event in protocol["members"]}}
    return public_summary(protocol, protocol_sha, batch, locks, settlements, official=official_rows)


def settle(path, capture=None, *, clock=now_utc, cohort=None, artifact=None):
    with closing(connect(path, read_only=False, create=False)) as conn:
        now = second(clock)
        state = ledger_state(conn)
        protocol, _, batches, locks, settlements = state
        check_cohort(protocol, cohort)
        policy = protocol.get("official_policy")
        if artifact is not None:
            capture = load_official(*artifact, policy=policy)
        if not batches:
            raise ValueError("record the first lock batch before adjudicating finals")
        official = documents(conn, "official_batch")
        index = validate_settlements(locks, settlements, official, policy)
        evidence = capture.evidence()
        if capture.sha256 in official:
            if official[capture.sha256][0]["evidence"] != evidence:
                raise ValueError("inconsistent official capture metadata")
            return summarize(state, index.rows)

        batch, _ = next(reversed(batches.values()))
        previous_official_clock = max((doc["ingested_at"] for doc, _ in official.values()), default="")
        if (stamp(capture.observed_at) >= now
                or now.strftime(UTC) < max(batch["recorded_at"], previous_official_clock)):
            raise ValueError("official capture must be observed strictly before a real adjudication")
        if policy is not None:
            for registry in capture.registry.values():
                registered_sources(registry, policy)
        if not capture.rows or any(row["game"] not in locks or row["game"] not in capture.registry
                                   or row["source"] not in capture.registry[row["game"]]
                                   or stamp(row["recorded_at"]) > stamp(capture.observed_at)
                                   for row in capture.rows):
            raise ValueError("official capture must address already locked games and registered sources")
        recorded = {"ingested_at": now.strftime(UTC), "evidence": evidence}
        # Retain every conflicting version in approved immutable capture batches.
        official_sha = insert(conn, "official_batch", capture.sha256, recorded)
        for game in sorted(index.append(evidence)):
            if game in settlements:
                continue
            doc = settlement_document(*locks[game], official_sha, index.rows[game], recorded["ingested_at"],
                                      policy)
            if doc is not None:
                settlements[game] = (doc, insert(conn, "settlement", game, doc))
        if second(clock) < now:
            raise ValueError("clock moved backwards during adjudication")
        result = summarize(state, index.rows)
        conn.commit()
        return result


def readback(path, *, cohort=None):
    with closing(connect(path, read_only=True)) as conn:
        conn.execute("BEGIN")
        state = ledger_state(conn)
        check_cohort(state[0], cohort)
        return summarize_stored(conn, state)


def record(path, capture, *, persist, clock=now_utc, cohort=None):
    provenance = implementation()
    config_sha = model_digest(provenance)
    if not persist and not path.exists():
        now = second(clock)
        protocol = declare(capture, now, config_sha, cohort=cohort)
        return dry_assessment(protocol, digest(canonical(protocol)), {}, {}, {}, capture, now, provenance)
    with closing(connect(path, read_only=not persist, create=False)) as conn:
        if not persist:
            conn.execute("BEGIN")
        now = second(clock)
        if documents(conn, "protocol"):
            protocol, protocol_sha, batches, locks, settlements = ledger_state(conn)
            check_cohort(protocol, cohort)
            if protocol["config_sha256"] != config_sha:
                raise ValueError("recipe or config differs from frozen declaration")
            if capture.sha256 in batches and persist:
                if batches[capture.sha256][0]["capture"] != capture.evidence():
                    raise ValueError("capture metadata differs from recorded batch")
                return summarize_stored(conn, (protocol, protocol_sha, batches, locks, settlements))
            if now <= stamp(protocol["declared_at"]):
                if persist:
                    raise ValueError("lock clock must follow declaration")
            if batches:
                last, _ = next(reversed(batches.values()))
                if (now < stamp(last["recorded_at"]) or
                        capture.observed_at <= last["capture"]["observed_at"]):
                    raise ValueError("clock or approved capture does not advance")
            elif protocol["declaration_capture"] != capture.evidence():
                raise ValueError("first lock must use the declaration capture")
        else:
            raise ValueError("freeze the cohort declaration first")
        check_fresh(capture, now)
        if not persist:
            return dry_assessment(protocol, protocol_sha, batches, locks, settlements, capture, now, provenance)

        assessments, additions, history, history_sha = prepare(
            capture, now, protocol, protocol_sha, locks, batches, provenance)
        # prepare is source-pinned. Bind receipt metadata before its first hash.
        for doc in additions.values():
            doc["cohort_id"] = protocol["cohort_id"]
        new_shas = {key: insert(conn, "frozen_lock", key, doc) for key, doc in additions.items()}
        batch = {"recorded_at": now.strftime(UTC), "capture": capture.evidence(), "history": history,
                 "history_sha256": history_sha, "assessments": assessments, "locks": new_shas}
        insert(conn, "batch", capture.sha256, batch)
        result = summarize_stored(conn, ledger_state(conn))
        before_commit = second(clock)
        check_fresh(capture, before_commit)
        if before_commit < now or any(stamp(doc["event"]["scheduled_tip_utc"]) <= before_commit
                                      for doc in additions.values()):
            raise ValueError("clock moved backwards or a tip passed during the transaction")
        conn.commit()
        return result


def dry_assessment(protocol, protocol_sha, batches, locks, settlements, capture, now, provenance):
    assessments, _, _, _ = prepare(capture, now, protocol, protocol_sha, locks, batches, provenance)
    batch = {"recorded_at": now.strftime(UTC), "capture": capture.evidence(), "assessments": assessments}
    return public_summary(protocol, protocol_sha, batch, locks, settlements, dry_run=True)


def live_path(*, future=False):
    directory = ROOT / "private-data"
    path = directory / ("paired-prospective-future.sqlite" if future else DB_NAME)
    if directory.is_symlink() or path.is_symlink() or (path.exists() and
                                                     (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError("use the dedicated regular ledger file in this worktree")
    for suffix in ("-journal", "-wal", "-shm"):
        if Path(str(path) + suffix).is_symlink():
            raise ValueError("ledger sidecar must stay in this worktree")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("dry-run", "declare", "lock", "readback", "settle"))
    parser.add_argument("--approved-capture", type=int, default=1, help="one-based registered capture index")
    parser.add_argument("--approved-official", type=int, default=1,
                        help="one-based registered official artifact index")
    parser.add_argument("--capture-dir", help="directory containing approved captures "
                        "(default: $CBB_CAPTURE_DIR or ./private-data)")
    parser.add_argument("--cohort", choices=("legacy", "future"), default="legacy")
    args = parser.parse_args()
    try:
        future = args.cohort == "future"
        cohort = FUTURE_COHORT if future else None
        if future and cohort is None:
            raise ValueError("no approved future cohort")
        path = live_path(future=future)
        captures = cohort.captures if future else APPROVED
        official = cohort.official if future else APPROVED_OFFICIAL
        if args.command == "readback":
            result = readback(path, cohort=cohort)
        elif args.command == "settle":
            if not 1 <= args.approved_official <= len(official):
                parser.exit(1, "No approved official artifact at that index. No adjudication written.\n")
            result = settle(path, cohort=cohort, artifact=official[args.approved_official - 1])
        else:
            if not 1 <= args.approved_capture <= len(captures):
                raise ValueError("no such approved capture")
            if future and args.command == "declare" and args.approved_capture != 1:
                raise ValueError("declare using the first approved cohort capture")
            capture = load_capture(*captures[args.approved_capture - 1], directory=args.capture_dir)
            if args.command == "declare":
                path.parent.mkdir(mode=0o700, exist_ok=True)
                result = register(path, capture, cohort=cohort)
            else:
                result = record(path, capture, persist=args.command == "lock", cohort=cohort)
        print(json.dumps(result, sort_keys=True))
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, csv.Error):
        # No raw CSV row, source field, SQLite detail or evidence version leaves this process.
        parser.exit(1, "Prospective operation rejected. Check approved capture, cutoff, configuration and ledger.\n")


if __name__ == "__main__":
    main()

"""Predeclared, clock-stamped paired evaluation. Local attestations are not source audits."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
from statistics import mean
from urllib.parse import urlsplit

from observations import KEY, UTC, stamp, verify_url

MODEL = "last5-margin-plus-frozen-home-edge-v1"
MATCH_FIELDS = {"game", "home", "away", "tipoff", "division", "neutral"}


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _utc_now():
    return datetime.now(timezone.utc)


def _now(clock):
    value = (clock or _utc_now)()
    if value.utcoffset() is None:
        raise ValueError("clock must be timezone-aware")
    return value.astimezone(timezone.utc).strftime(UTC)


def open_cohort(path, *, read_only=False):
    target = Path(path).resolve().as_uri() + "?mode=ro" if read_only else str(path)
    conn = sqlite3.connect(target, uri=read_only)
    conn.row_factory = sqlite3.Row
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if tables - {"cohort_protocol", "cohort_receipt", "cohort_lock", "cohort_settlement"}:
        conn.close()
        raise ValueError("use a separate cohort database; legacy evidence is never migrated")
    if not read_only:
        with conn:
            conn.executescript("""
CREATE TABLE IF NOT EXISTS cohort_protocol (
    id INTEGER PRIMARY KEY CHECK(id=1), declared_at TEXT NOT NULL,
    document TEXT NOT NULL, sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cohort_receipt (
    id INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL, document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cohort_lock (
    game TEXT PRIMARY KEY, locked_at TEXT NOT NULL, document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cohort_settlement (
    game TEXT PRIMARY KEY REFERENCES cohort_lock(game), settled_at TEXT NOT NULL, document TEXT NOT NULL);
""")
            for table in ("cohort_protocol", "cohort_receipt", "cohort_lock", "cohort_settlement"):
                for action in ("UPDATE", "DELETE"):
                    conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()} BEFORE {action} ON {table} "
                                 "BEGIN SELECT RAISE(ABORT, 'immutable cohort evidence'); END")
    return conn


def _identifier(value):
    if not isinstance(value, str) or not KEY.fullmatch(value):
        raise ValueError("expected stable identifiers")


def _match(row, *, unknown_tip=False):
    for field in ("game", "home", "away"):
        _identifier(row[field])
    if row["home"] == row["away"] or row["division"] != "NCAA-D1" or type(row["neutral"]) is not bool:
        raise ValueError("expected distinct Division I teams and explicit neutral site")
    if row["tipoff"] is not None or not unknown_tip:
        stamp(row["tipoff"])


def _protocol(conn):
    row = conn.execute("SELECT * FROM cohort_protocol WHERE id=1").fetchone()
    if row is None:
        raise ValueError("declare a cohort first")
    return {**json.loads(row["document"]), "declared_at": row["declared_at"], "sha256": row["sha256"]}


def _check_clock(conn, now):
    # No public write operation accepts a timestamp from an evidence file.
    latest = conn.execute("""SELECT max(t) FROM (
        SELECT declared_at t FROM cohort_protocol UNION ALL SELECT recorded_at FROM cohort_receipt
        UNION ALL SELECT locked_at FROM cohort_lock UNION ALL SELECT settled_at FROM cohort_settlement)
    """).fetchone()[0]
    if latest and now < latest:
        raise ValueError("clock moved backwards; investigate before writing")


def declare(conn, spec, *, mode="prospective", clock=None):
    if mode not in {"prospective", "fixture"}:
        raise ValueError("historical runs cannot be declared prospective")
    if set(spec) != {"cohort_id", "games", "sources", "home_edge", "baseline_evidence"}:
        raise ValueError("invalid declaration fields")
    _identifier(spec["cohort_id"])
    edge = spec["home_edge"]
    if type(edge) not in (int, float) or not math.isfinite(edge) or abs(edge) > 999:
        raise ValueError("expected finite frozen home edge")
    baseline = spec["baseline_evidence"]
    if not isinstance(baseline, dict) or set(baseline) != {"provenance", "games"} or not isinstance(baseline["provenance"], str) or not baseline["provenance"].strip() or not baseline["games"]:
        raise ValueError("embed baseline games and provenance, not an untraceable constant")
    if not spec["sources"]:
        raise ValueError("declare authorized sources")
    for source, evidence in spec["sources"].items():
        _identifier(source)
        if set(evidence) != {"url", "authorization"} or not isinstance(evidence["authorization"], str) or not evidence["authorization"].strip():
            raise ValueError("source authorization attestation required")
        verify_url(evidence["url"])
        host = urlsplit(evidence["url"]).hostname
        if mode == "prospective" and (host == "example.org" or host.endswith((".example", ".example.org", ".invalid", ".test"))):
            raise ValueError("synthetic sources cannot support a prospective declaration")
    now = _now(clock)
    margins, training_ids = [], set()
    for row in baseline["games"]:
        if set(row) != {"game", "source", "tipoff", "home_points", "away_points", "neutral", "division"}:
            raise ValueError("invalid baseline evidence fields")
        if row["neutral"] is not False or row["division"] != "NCAA-D1":
            raise ValueError("baseline requires non-neutral Division I finals")
        _identifier(row["game"])
        if row["game"] in training_ids or row["source"] not in spec["sources"]:
            raise ValueError("baseline game must be unique and source authorized")
        training_ids.add(row["game"])
        if stamp(row["tipoff"]) >= stamp(now):
            raise ValueError("baseline evidence must precede declaration")
        if not all(type(row[k]) is int and 0 <= row[k] <= 999 for k in ("home_points", "away_points")) or row["home_points"] == row["away_points"]:
            raise ValueError("invalid baseline final score")
        margins.append(row["home_points"]-row["away_points"])
    if not math.isclose(edge, mean(margins), rel_tol=0, abs_tol=1e-12):
        raise ValueError("home edge must equal the mean of embedded non-neutral training margins")
    games = spec["games"]
    if len(games) < 50:
        raise ValueError("predeclare at least 50 games")
    for game in games:
        if set(game) != MATCH_FIELDS:
            raise ValueError("invalid game fields")
        _match(game)
        if game["tipoff"] <= now:
            raise ValueError("all cohort games must be strictly in the future")
    if len({g["game"] for g in games}) != len(games):
        raise ValueError("duplicate cohort game")
    if len({(g["home"], g["away"], g["tipoff"]) for g in games}) != len(games):
        raise ValueError("duplicate matchup under different IDs")
    span = (max(stamp(g["tipoff"]) for g in games) - min(stamp(g["tipoff"]) for g in games)).total_seconds()/86400
    if span < 14:
        raise ValueError("cohort must span at least 14 elapsed days")
    if training_ids & {g["game"] for g in games}:
        raise ValueError("baseline and cohort game IDs must be disjoint")
    document = _json({**spec, "mode": mode, "model": MODEL, "engine_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
                      "cohort_span_days": span})
    with conn:
        conn.execute("INSERT INTO cohort_protocol VALUES (1,?,?,?)", (now, document, sha256(document.encode()).hexdigest()))
    return _protocol(conn)


def capture(conn, rows, *, clock=None):
    protocol = _protocol(conn)
    games = {g["game"]: g for g in protocol["games"]}
    now = _now(clock)
    if not rows:
        raise ValueError("nothing to capture")
    ids = []
    seen = set()
    with conn:
        _check_clock(conn, now)
        for row in rows:
            expected = MATCH_FIELDS | {"source", "status"}
            if row.get("status") == "final":
                expected |= {"home_points", "away_points"}
            if set(row) != expected:
                raise ValueError("invalid capture fields; timestamps are assigned by the local clock")
            _match(row, unknown_tip=True)
            if row["source"] not in protocol["sources"]:
                raise ValueError("source not in frozen authorization registry")
            if row["status"] not in {"scheduled", "postponed", "cancelled", "final"}:
                raise ValueError("invalid state")
            if row["game"] in games and any(row[k] != games[row["game"]][k] for k in ("home", "away", "neutral", "division")):
                raise ValueError("cohort matchup identity mismatch")
            if row["status"] == "final":
                if (row["tipoff"] is None or row["tipoff"] >= now or row["home_points"] == row["away_points"]
                        or not all(type(row[k]) is int and 0 <= row[k] <= 999 for k in ("home_points", "away_points"))):
                    raise ValueError("final must follow tipoff and contain valid unequal scores")
            key = row["game"], row["source"]
            if key in seen:
                raise ValueError("capture one state per source/game per batch")
            seen.add(key)
            document = _json(row)
            # Tied source times would make latest-evidence selection ambiguous.
            for old in conn.execute("SELECT document FROM cohort_receipt WHERE recorded_at=?", (now,)):
                old = json.loads(old[0])
                if (old["game"], old["source"]) == key:
                    raise ValueError("source/game already captured at this second")
            ids.append(conn.execute("INSERT INTO cohort_receipt(recorded_at,document) VALUES (?,?)", (now, document)).lastrowid)
    return {"recorded_at": now, "receipt_ids": ids}


def _receipts(conn, cutoff):
    return [{**json.loads(r["document"]), "id": r["id"], "recorded_at": r["recorded_at"]}
            for r in conn.execute("SELECT * FROM cohort_receipt WHERE recorded_at<? ORDER BY recorded_at,id", (cutoff,))]


def _signature(row):
    return tuple(row.get(k) for k in ("home", "away", "neutral", "division", "tipoff", "status", "home_points", "away_points"))


def _latest(rows):
    by_source = {}
    for row in rows:
        by_source[row["source"]] = row
    values = list(by_source.values())
    return values, len({_signature(r) for r in values}) > 1


def _prediction(protocol, match, receipts, now):
    schedule_rows = [r for r in receipts if r["game"] == match["game"]]
    if now >= match["tipoff"]:
        return {"reason": "at_or_after_tip"}
    if any(r["tipoff"] != match["tipoff"] or r["status"] != "scheduled" for r in schedule_rows):
        return {"reason": "schedule_changed_or_early_final"}
    latest, conflict = _latest(schedule_rows)
    if conflict:
        return {"reason": "ambiguous_schedule"}
    if not latest:
        return {"reason": "missing_schedule"}
    if any((stamp(now)-stamp(r["recorded_at"])).total_seconds() > 72*3600 for r in latest):
        return {"reason": "stale_schedule"}
    by_game = defaultdict(list)
    for row in receipts:
        if row["game"] != match["game"]:
            by_game[row["game"]].append(row)
    forms, features = {}, []
    for team in (match["home"], match["away"]):
        history = []
        for rows in by_game.values():
            if not any(team in (r["home"], r["away"]) for r in rows):
                continue
            current, ambiguous = _latest(rows)
            if ambiguous:
                return {"reason": "ambiguous_history"}
            row = current[0]
            if row["status"] != "final" or team not in (row["home"], row["away"]):
                continue
            if row["tipoff"] >= now:
                return {"reason": "after_cutoff_history"}
            history.append((row, current))
        history.sort(key=lambda pair: pair[0]["tipoff"], reverse=True)
        if len(history) < 5:
            return {"reason": "missing_history"}
        if len({r["tipoff"] for r, _ in history}) != len(history):
            return {"reason": "ambiguous_history_order"}
        chosen = history[:5]
        forms[team] = mean((r["home_points"]-r["away_points"])*(1 if r["home"] == team else -1) for r, _ in chosen)
        features.extend(r["id"] for _, sources in chosen for r in sources)
    edge = 0.0 if match["neutral"] else protocol["home_edge"]
    return {"candidate": edge + (forms[match["home"]]-forms[match["away"]])/2, "home_edge": edge,
            "team_form": forms, "feature_receipts": sorted(set(features)), "schedule_receipts": [r["id"] for r in latest]}


def lock(conn, game, *, clock=None):
    protocol = _protocol(conn)
    match = next((g for g in protocol["games"] if g["game"] == game), None)
    if match is None:
        raise ValueError("game is outside the predeclared cohort")
    if protocol["engine_sha256"] != sha256(Path(__file__).read_bytes()).hexdigest():
        raise ValueError("engine changed after declaration; no model changes within a cohort")
    now = _now(clock)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        _check_clock(conn, now)
        if conn.execute("SELECT 1 FROM cohort_lock WHERE game=?", (game,)).fetchone():
            raise ValueError("game already locked or skipped")
        prediction = _prediction(protocol, match, _receipts(conn, now), now)
        result = {"game": game, "locked_at": now, "protocol_sha256": protocol["sha256"],
                  "status": "skipped" if "reason" in prediction else "locked", **prediction}
        conn.execute("INSERT INTO cohort_lock VALUES (?,?,?)", (game, now, _json(result)))
    return result


def _outcome(match, locked, receipts):
    rows = [r for r in receipts if r["game"] == match["game"] and r["recorded_at"] >= locked["locked_at"]]
    changed = [r for r in rows if r["tipoff"] != match["tipoff"] or r["status"] in {"postponed", "cancelled"}]
    finals = [r for r in rows if r["status"] == "final"]
    result = {"outcome_receipts": [r["id"] for r in rows]}
    if changed:
        return {**result, "status": "void_schedule_changed"}
    if any(r["recorded_at"] <= match["tipoff"] for r in finals):
        return {**result, "status": "void_early_final"}
    if not finals:
        return {**result, "status": "pending_final"}
    if len({_signature(r) for r in finals}) != 1:
        return {**result, "status": "pending_conflict"}
    row = finals[0]
    return {**result, "status": "scored", "home_points": row["home_points"], "away_points": row["away_points"],
            "actual_margin": row["home_points"]-row["away_points"]}


def settle(conn, game, *, clock=None):
    protocol = _protocol(conn)
    now = _now(clock)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        _check_clock(conn, now)
        first = conn.execute("SELECT document FROM cohort_settlement WHERE game=?", (game,)).fetchone()
        if first:
            return json.loads(first[0])
        row = conn.execute("SELECT document FROM cohort_lock WHERE game=? AND locked_at<?", (game, now)).fetchone()
        if row is None or json.loads(row[0])["status"] != "locked":
            raise ValueError("a strictly earlier paired lock is required")
        match = next(g for g in protocol["games"] if g["game"] == game)
        result = {"game": game, "settled_at": now, **_outcome(match, json.loads(row[0]), _receipts(conn, now))}
        if result["status"] not in {"pending_final", "pending_conflict"}:
            conn.execute("INSERT INTO cohort_settlement VALUES (?,?,?)", (game, now, _json(result)))
    return result


def _metrics(scored):
    if not scored:
        return None, {}
    deltas = [r["candidate_absolute_error"]-r["home_edge_absolute_error"] for r in scored]
    average = mean(deltas)
    clusters = defaultdict(list)
    for row, delta in zip(scored, deltas):
        clusters[row["tipoff"][:10]].append(delta)
    days = len(clusters)
    se = math.sqrt(days/(days-1)*sum(sum(x-average for x in values)**2 for values in clusters.values()))/len(scored) if days > 1 else None
    metrics = {"n": len(scored), "utc_day_clusters": days,
               "mae": {key: mean(r[key+"_absolute_error"] for r in scored) for key in ("candidate", "home_edge")},
               "mean_error_difference": average, "negative_difference_favors": "candidate",
               "candidate_better": sum(d < 0 for d in deltas), "tied": sum(d == 0 for d in deltas),
               "home_edge_better": sum(d > 0 for d in deltas), "day_cluster_standard_error": se,
               "approximate_95_percent_interval": [average-1.96*se, average+1.96*se] if se is not None else None,
               "uncertainty_note": "Descriptive normal approximation clustered by UTC game day; small/dependent samples are not proof of superiority."}
    reliability = {}
    for key in ("candidate", "home_edge"):
        bins = []
        for low, high, label in ((-math.inf, 0, "<=0"), (0, 10, "(0,10]"), (10, math.inf, ">10")):
            group = [r for r in scored if low < r["lock"][key] <= high]
            bins.append({"predicted_margin_bin": label, "n": len(group),
                         "mean_prediction": mean(r["lock"][key] for r in group) if group else None,
                         "mean_actual": mean(r["settlement"]["actual_margin"] for r in group) if group else None,
                         "mae": mean(r[key+"_absolute_error"] for r in group) if group else None})
        reliability[key] = bins
    return metrics, reliability


def report(conn, *, clock=None):
    protocol = _protocol(conn)
    now = _now(clock)
    if now <= protocol["declared_at"]:
        raise ValueError("report cutoff must follow declaration")
    receipts = _receipts(conn, now)
    locks = {r["game"]: json.loads(r["document"]) for r in conn.execute("SELECT * FROM cohort_lock WHERE locked_at<?", (now,))}
    settlements = {r["game"]: json.loads(r["document"]) for r in conn.execute("SELECT * FROM cohort_settlement WHERE settled_at<?", (now,))}
    rows = []
    for match in protocol["games"]:
        game = match["game"]
        row = {**match, "status": "missed_lock" if match["tipoff"] <= now else "not_locked"}
        if game in locks:
            locked = locks[game]
            row.update(lock=locked, status=locked["status"])
            if locked["status"] == "locked":
                current = _outcome(match, locked, receipts)
                row.update(current_outcome=current)
                first = settlements.get(game)
                if first:
                    row.update(settlement=first, status=first["status"])
                    if first["status"] == "scored" and (current["status"] != "scored" or any(current.get(k) != first[k] for k in ("home_points", "away_points"))):
                        row["status"] = "requires_review"
                    if row["status"] == "scored":
                        for key in ("candidate", "home_edge"):
                            row[key+"_absolute_error"] = abs(locked[key]-first["actual_margin"])
                else:
                    row["status"] = "awaiting_settlement" if current["status"] == "scored" else current["status"]
        rows.append(row)
    scored = [r for r in rows if r["status"] == "scored"]
    metrics, reliability = _metrics(scored)
    span = (max(stamp(r["tipoff"]) for r in scored)-min(stamp(r["tipoff"]) for r in scored)).total_seconds()/86400 if scored else 0
    counts = dict(Counter(r["status"] for r in rows))
    return {"mode": protocol["mode"], "before_utc": now, "protocol": protocol, "cohort_size": len(rows),
            "cohort_span_days": protocol["cohort_span_days"], "scored_span_days": span,
            "counts": counts, "skip_reasons": dict(Counter(r["lock"]["reason"] for r in rows if r["status"] == "skipped")),
            "coverage": {"locked": sum(r["status"] == "locked" for r in locks.values()), "scored": len(scored),
                         "denominator": len(rows), "scored_fraction": len(scored)/len(rows)},
            "paired": metrics, "reliability": reliability, "reliability_note": "Margin bins, not calibrated win probabilities; scored pairs only.",
            "sample_target_met": len(scored) >= 50 and span >= 14,
            "live_verdict": "not_prospective_evidence" if protocol["mode"] == "fixture" else "pending_authorized_source_and_live_evidence_audit",
            "limitations": "Local clock and operator-attested sources/Division I identities; no independent verification or tamper-proof storage. Missing and corrected games can bias the scored subset.",
            "games": rows, "receipts": receipts}


def demo_spec(base):
    return {"cohort_id": "synthetic-50-game-demo", "home_edge": 2.0,
            "baseline_evidence": {"provenance": "Synthetic non-neutral training final; no real-world claim.",
                                  "games": [{"game": "syn-training", "source": "synthetic",
                                             "tipoff": (base-timedelta(days=10)).strftime(UTC),
                                             "home_points": 72, "away_points": 70, "neutral": False, "division": "NCAA-D1"}]},
            "sources": {"synthetic": {"url": "https://sports.example/schedule", "authorization": "Fictional local test data only"}},
            "games": [{"game": f"syn-{i:02}", "home": "syn-home", "away": "syn-away", "division": "NCAA-D1", "neutral": False,
                       "tipoff": (base+timedelta(days=1+14*i/49, hours=18)).strftime(UTC)} for i in range(50)]}


def demo(conn):
    """Persist a reproducible synthetic lifecycle, never an actual prospective trial."""
    base = datetime(2030, 1, 1, tzinfo=timezone.utc)
    spec = demo_spec(base)
    declare(conn, spec, mode="fixture", clock=lambda: base)
    history = []
    for team, margin in (("syn-home", 10), ("syn-away", 2)):
        for i in range(5):
            history.append({"game": f"{team}-prior-{i}", "home": team, "away": f"syn-opponent-{i}",
                            "division": "NCAA-D1", "neutral": False, "tipoff": (base-timedelta(days=6-i)).strftime(UTC),
                            "source": "synthetic", "status": "final", "home_points": 70+margin, "away_points": 70})
    # Missing evidence is a permanent, visible skip, not removed from the cohort.
    lock(conn, "syn-00", clock=lambda: base+timedelta(seconds=1))
    capture(conn, history, clock=lambda: base+timedelta(seconds=2))
    for i, match in enumerate(spec["games"][1:], 1):
        tip = stamp(match["tipoff"])
        schedule = {**match, "source": "synthetic", "status": "scheduled"}
        capture(conn, [schedule], clock=lambda: tip-timedelta(hours=2))
        lock(conn, match["game"], clock=lambda: tip-timedelta(hours=1))
        if i == 1:
            capture(conn, [{**schedule, "tipoff": None, "status": "postponed"}], clock=lambda: tip-timedelta(minutes=30))
        final = {**schedule, "status": "final", "home_points": 80, "away_points": 75}
        capture(conn, [final], clock=lambda: tip+timedelta(hours=2))
        settle(conn, match["game"], clock=lambda: tip+timedelta(hours=2, seconds=1))
        if i == 2:
            capture(conn, [{**final, "home_points": 81}], clock=lambda: tip+timedelta(hours=2, seconds=2))
    return report(conn, clock=lambda: base+timedelta(days=30))

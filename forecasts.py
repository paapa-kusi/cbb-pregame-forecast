"""Clock-locked paired margin forecasts and immutable first adjudication."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
from statistics import mean

from observations import KEY, UTC, open_ledger, replay


def open_forecasts(path, *, read_only=False):
    conn = open_ledger(path, read_only=read_only)
    conn.execute("PRAGMA foreign_keys=ON")
    if read_only:
        return conn
    with conn:
        conn.executescript("""
CREATE TABLE IF NOT EXISTS forecast (
    game TEXT PRIMARY KEY,
    issued_at TEXT NOT NULL CHECK(issued_at < frozen_tipoff),
    frozen_tipoff TEXT NOT NULL,
    candidate REAL NOT NULL,
    home_edge REAL NOT NULL,
    model_id TEXT NOT NULL,
    schedule_receipts TEXT NOT NULL,
    issue_watermark INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS adjudication (
    game TEXT PRIMARY KEY REFERENCES forecast(game),
    settled_at TEXT NOT NULL,
    settlement_watermark INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('scored','void_schedule_changed','void_early_final')),
    actual_margin INTEGER,
    outcome_receipts TEXT NOT NULL,
    CHECK((status = 'scored') = (actual_margin IS NOT NULL))
);
CREATE TRIGGER IF NOT EXISTS forecast_no_update BEFORE UPDATE ON forecast
BEGIN SELECT RAISE(ABORT, 'immutable forecast'); END;
CREATE TRIGGER IF NOT EXISTS forecast_no_delete BEFORE DELETE ON forecast
BEGIN SELECT RAISE(ABORT, 'immutable forecast'); END;
CREATE TRIGGER IF NOT EXISTS adjudication_no_update BEFORE UPDATE ON adjudication
BEGIN SELECT RAISE(ABORT, 'immutable settlement'); END;
CREATE TRIGGER IF NOT EXISTS adjudication_no_delete BEFORE DELETE ON adjudication
BEGIN SELECT RAISE(ABORT, 'immutable settlement'); END;
""")
    return conn


def _utc_now():
    return datetime.now(timezone.utc)


def _now(clock):
    value = clock()
    if value.utcoffset() is None:
        raise ValueError("clock must be timezone-aware")
    return value.astimezone(timezone.utc).strftime(UTC)


@contextmanager
def _atomic(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def issue(conn, game, candidate, home_edge, model_id, *, clock=_utc_now):
    if not all(isinstance(x, str) and KEY.fullmatch(x) for x in (game, model_id)):
        raise ValueError("game and model must be stable identifiers")
    if not all(type(x) in (int, float) and math.isfinite(x) and abs(x) <= 999 for x in (candidate, home_edge)):
        raise ValueError("expected finite candidate and baseline home-minus-away margins")
    with _atomic(conn):
        now = _now(clock)
        if conn.execute("SELECT 1 FROM forecast WHERE game=?", (game,)).fetchone():
            raise ValueError("a paired forecast was already issued for this game")
        if conn.execute("SELECT 1 FROM observation WHERE game=? AND observed_at>=?", (game, now)).fetchone():
            raise ValueError("future or exact-boundary evidence exists; investigate clock and capture times")
        schedule = replay(conn, game, now)
        if schedule["status"] != "scheduled":
            raise ValueError("cannot issue without strictly pre-tip fresh scheduled evidence: " + schedule["status"])
        eligible = [r for r in schedule["evidence"] if r["source"] in schedule["fresh_sources"]]
        frozen_tipoff = eligible[0]["tipoff"]
        # A post-tip outcome or inconsistent earlier scheduled tip cannot be erased by a new schedule.
        if conn.execute("""
            SELECT 1 FROM observation WHERE game=? AND observed_at<? AND
            (status='final' OR (status='scheduled' AND tipoff<=?))
        """, (game, now, now)).fetchone():
            raise ValueError("game already has final evidence or a previously elapsed tip; review manually")
        watermark = conn.execute("SELECT coalesce(max(id),0) FROM observation").fetchone()[0]
        row = (game, now, frozen_tipoff, float(candidate), float(home_edge), model_id,
               json.dumps([r["id"] for r in eligible]), watermark)
        conn.execute("INSERT INTO forecast VALUES (?,?,?,?,?,?,?,?)", row)
        return dict(conn.execute("SELECT * FROM forecast WHERE game=?", (game,)).fetchone())


def settle(conn, game, *, clock=_utc_now):
    with _atomic(conn):
        now = _now(clock)
        forecast = conn.execute("SELECT * FROM forecast WHERE game=?", (game,)).fetchone()
        if forecast is None:
            raise ValueError("no paired forecast issued for game")
        recorded = conn.execute("SELECT * FROM adjudication WHERE game=?", (game,)).fetchone()
        if recorded is not None:
            return dict(recorded)
        if now <= forecast["issued_at"]:
            raise ValueError("settlement clock must follow issuance")
        rows = list(conn.execute("""
            SELECT * FROM observation WHERE game=? AND observed_at<? AND
            (observed_at>=? OR id>?) ORDER BY observed_at,id
        """, (game, now, forecast["issued_at"], forecast["issue_watermark"])))
        frozen = forecast["frozen_tipoff"]
        changed = [r for r in rows if r["status"] in {"postponed", "cancelled"} or r["tipoff"] != frozen]
        early = [r for r in rows if r["status"] == "final" and r["observed_at"] <= frozen]
        finals = [r for r in rows if r["status"] == "final" and r["observed_at"] > frozen]
        actual = None
        if changed:
            status, receipts = "void_schedule_changed", changed
        elif early:
            status, receipts = "void_early_final", early
        elif now <= frozen or not finals:
            return {"game": game, "status": "pending_final"}
        else:
            # Identical final receipts corroborate; different final receipts are
            # not silently overwritten or selected by insertion order.
            scores = {(r["home_points"], r["away_points"]) for r in finals}
            if len(scores) != 1:
                return {"game": game, "status": "pending_conflict", "receipt_count": len(finals)}
            home, away = scores.pop()
            actual, status, receipts = home - away, "scored", finals
        watermark = conn.execute("SELECT coalesce(max(id),0) FROM observation").fetchone()[0]
        result = (game, now, watermark, status, actual, json.dumps([r["id"] for r in receipts]))
        conn.execute("INSERT INTO adjudication VALUES (?,?,?,?,?,?)", result)
        return dict(conn.execute("SELECT * FROM adjudication WHERE game=?", (game,)).fetchone())


# Correlated against forecast f and adjudication a, with an exclusive cutoff.
_AMENDMENT_EXISTS = """EXISTS (
    SELECT 1 FROM observation n WHERE n.game=f.game AND n.id>a.settlement_watermark AND n.observed_at<?
    AND (n.tipoff IS NOT f.frozen_tipoff OR n.status IN ('postponed','cancelled')
      OR (n.status='final' AND (n.home_points-n.away_points<>a.actual_margin
        OR n.observed_at<=f.frozen_tipoff))))"""


def paired(conn, *, clock=_utc_now):
    now = _now(clock)
    joined = list(conn.execute(f"""
        SELECT f.game, f.model_id, f.candidate, f.home_edge, a.status, a.actual_margin,
               {_AMENDMENT_EXISTS} AS amended
        FROM forecast f LEFT JOIN adjudication a ON a.game=f.game AND a.settled_at<?
        WHERE f.issued_at<? ORDER BY f.game
    """, (now, now, now)))
    cohorts = {}
    for row in joined:
        bucket = cohorts.setdefault(row["model_id"], [])
        bucket.append(row)

    def summarize(rows):
        scored = [r for r in rows if r["status"] == "scored" and not r["amended"]]
        return {
            "issued": len(rows), "scored": len(scored),
            "void": sum(r["status"] is not None and r["status"] != "scored" for r in rows),
            "requires_review": sum(r["status"] == "scored" and r["amended"] for r in rows),
            "unresolved": sum(r["status"] is None for r in rows),
            "mae": {k: round(mean(abs(r[k] - r["actual_margin"]) for r in scored), 4)
                    for k in ("candidate", "home_edge")} if scored else None,
        }

    return {"mode": "prospective_frozen_paired_margin", **summarize(joined),
            "by_model_id": {version: summarize(rows) for version, rows in cohorts.items()}}

"""Separate retrospective publication-day replay from prospectively observed evidence."""
from contextlib import closing, nullcontext
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

ARCHIVE = Path(__file__).parent / "data" / "schedule-change.json"
UTC = "%Y-%m-%dT%H:%M:%SZ"
KEY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}")


def stamp(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("expected canonical UTC timestamp")
    parsed = datetime.strptime(value, UTC).replace(tzinfo=timezone.utc)
    if parsed.strftime(UTC) != value:
        raise ValueError("expected canonical UTC timestamp")
    return parsed


def day(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return parsed


def verify_url(value: str) -> None:
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or not parsed.path or any(char.isspace() for char in value)):
        raise ValueError("source must be a public HTTPS evidence URL without credentials")


@dataclass(frozen=True)
class Archive:
    fixture: dict

    @classmethod
    def load(cls, path=ARCHIVE):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        rows = fixture["observations"]
        if [row["status"] for row in rows] != ["postponed", "rescheduled", "final"]:
            raise ValueError("invalid curated case progression")
        dates = [day(row["published_on"]) for row in rows]
        if sorted(set(dates)) != dates:
            raise ValueError("archive publication dates must be unique and chronological")
        for row in rows:
            verify_url(row["url"])
        return cls(fixture)

    def before(self, cutoff: str) -> dict:
        cutoff_date = day(cutoff)
        sources = [row for row in self.fixture["observations"] if day(row["published_on"]) < cutoff_date]
        return {"mode": "curated_publication_day_reconstruction",
                "game_id": self.fixture["game_id"], "matchup": self.fixture["matchup"], "before_day_et": cutoff,
                "status": sources[-1]["status"] if sources else "no_evidence", "evidence": sources}


def open_ledger(path: str | Path, *, read_only: bool = False):
    target = Path(path).resolve().as_uri() + "?mode=ro" if read_only else str(path)
    conn = sqlite3.connect(target, uri=read_only)
    conn.row_factory = sqlite3.Row
    if read_only:
        return conn
    with conn:
        conn.executescript("""
CREATE TABLE IF NOT EXISTS observation (
    id INTEGER PRIMARY KEY,
    game TEXT NOT NULL,
    source TEXT NOT NULL,
    url TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    tipoff TEXT,
    status TEXT NOT NULL CHECK(status IN ('scheduled','postponed','cancelled','final')),
    home_points INTEGER,
    away_points INTEGER,
    state_sha256 TEXT NOT NULL,
    UNIQUE(game, source, observed_at)
);
CREATE INDEX IF NOT EXISTS by_game_at ON observation(game, source, observed_at DESC);
CREATE TRIGGER IF NOT EXISTS no_mutation BEFORE UPDATE ON observation
BEGIN SELECT RAISE(ABORT, 'append-only observation'); END;
CREATE TRIGGER IF NOT EXISTS no_deletion BEFORE DELETE ON observation
BEGIN SELECT RAISE(ABORT, 'append-only observation'); END;
""")
    return conn


def observe(conn, *, game, source, url, observed_at, tipoff, status, home_points=None, away_points=None, commit=True):
    if not all(isinstance(value, str) and KEY.fullmatch(value) for value in (game, source)):
        raise ValueError("game and source must be stable identifiers")
    verify_url(url)
    retrieved = stamp(observed_at)
    event = stamp(tipoff) if tipoff is not None else None
    if status not in {"scheduled", "postponed", "cancelled", "final"}:
        raise ValueError("unrecognized game state")
    if status == "final":
        if (event is not None and event >= retrieved) or home_points == away_points or not all(
            type(points) is int and 0 <= points <= 999 for points in (home_points, away_points)
        ):
            raise ValueError("invalid observed final")
    elif home_points is not None or away_points is not None:
        raise ValueError("only final games can carry results")
    state = [tipoff, status, home_points, away_points]
    digest = sha256(json.dumps(state, separators=(",", ":")).encode()).hexdigest()
    with (conn if commit else nullcontext()):
        conn.execute("""INSERT INTO observation(game, source, url, observed_at, tipoff, status,
                       home_points, away_points, state_sha256) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(game, source, observed_at) DO NOTHING""",
                     (game, source, url, observed_at, *state, digest))
        row = conn.execute("SELECT * FROM observation WHERE game=? AND source=? AND observed_at=?",
                           (game, source, observed_at)).fetchone()
        if row["state_sha256"] != digest or row["url"] != url:
            raise ValueError("cannot overwrite a prior observation; provide a new retrieval time")
    return row["id"]


def replay(conn, game: str, cutoff: str, max_age_hours: float = 72):
    target = stamp(cutoff)
    if max_age_hours <= 0:
        raise ValueError("max age must be positive")
    rows = [dict(row) for row in conn.execute("""
        WITH ranked AS (
            SELECT *, row_number() OVER (PARTITION BY source ORDER BY observed_at DESC) AS rank
            FROM observation WHERE game=? AND observed_at<?
        ) SELECT id, source, url, observed_at, tipoff, status, home_points, away_points, state_sha256
        FROM ranked WHERE rank=1 ORDER BY source
        """, (game, cutoff))]
    fresh = [row for row in rows if (target - stamp(row["observed_at"])).total_seconds() <= max_age_hours * 3600]
    if not rows:
        status = "no_evidence"
    elif not fresh:
        status = "stale"
    elif len({row["state_sha256"] for row in fresh}) > 1:
        status = "conflict"
    else:
        view = fresh[0]
        status = view["status"]
        if status == "scheduled":
            if view["tipoff"] is None:
                status = "tipoff_unknown"
            elif view["tipoff"] <= cutoff:
                status = "tipoff_passed_without_verified_final"
    return {"mode": "prospective_retrieval_time", "game_id": game, "before_utc": cutoff,
            "status": status, "fresh_sources": [row["source"] for row in fresh], "evidence": rows}


def ingest_jsonl(db: str | Path, path: Path, observed_at: str | None = None):
    # The caller asserts that the file was observed at the supplied timestamp.
    # Stamp once per batch; collect and validate the whole batch before reversible writes.
    captured = observed_at or datetime.now(timezone.utc).strftime(UTC)
    stamp(captured)
    with path.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    if not rows:
        raise ValueError("nothing to capture")
    with closing(open_ledger(":memory:")) as validation:
        for row in rows:
            observe(validation, observed_at=captured, **row)
    with closing(open_ledger(db)) as ledger:
        # Savepoint makes the batch atomic even when a persistent row conflicts.
        ledger.execute("SAVEPOINT batch")
        try:
            ids = [observe_into_batch(ledger, observed_at=captured, row=row) for row in rows]
        except Exception:
            ledger.execute("ROLLBACK TO batch")
            ledger.execute("RELEASE batch")
            raise
        ledger.execute("RELEASE batch")
    return {"mode": "prospective_capture", "observed_at": captured,
            "input_count": len(rows), "observation_ids": ids}


def observe_into_batch(conn, observed_at, row):
    return observe(conn, observed_at=observed_at, **row, commit=False)

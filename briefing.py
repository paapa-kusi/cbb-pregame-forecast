"""Point-in-time tools over a synthetic fixture in an in-memory SQLite database."""

import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Literal

TIPOFF_TEXT = "2025-03-20T19:15:00Z"
TEAMS = ("McNeese", "Clemson")
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "mcneese-clemson.json"
FORM_LIMIT = 5


def parse_utc(value: str) -> datetime:
    pattern = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z"
    if not re.fullmatch(pattern, value):
        raise ValueError("expected a UTC timestamp with seconds and a Z suffix")
    seconds, separator, fraction = value[:-1].partition(".")
    if separator:
        # Python 3.10 accepts three or six fractional digits.
        seconds += "." + fraction.ljust(6, "0")
    return datetime.fromisoformat(seconds).replace(tzinfo=timezone.utc)


def utc_text(value: datetime, *, fixed_width: bool = False) -> str:
    if value.utcoffset() is None:
        raise ValueError("timestamp requires a timezone")
    utc = value.astimezone(timezone.utc)
    return utc.isoformat(timespec="microseconds" if fixed_width else "auto").replace("+00:00", "Z")


def fixture_timestamp(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return utc_text(parse_utc(value), fixed_width=True)
    except ValueError:
        return None


def valid_source_id(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


@dataclass(frozen=True)
class FixtureGame:
    source_id: str
    game_id: str
    team: str
    completed_at: str
    available_at: str
    points_for: int
    points_against: int
    conference: bool

    def sql_row(self) -> tuple[str, str, str, str | None, str | None, int, int, bool]:
        if not valid_source_id(self.source_id):
            raise ValueError("source ID must be nonblank text without outer whitespace")
        return (
            self.source_id, self.game_id, self.team,
            fixture_timestamp(self.completed_at), fixture_timestamp(self.available_at),
            self.points_for, self.points_against, self.conference,
        )


@dataclass(frozen=True)
class ExpectedSource:
    team: str
    game_id: str
    source_id: str | None


@dataclass(frozen=True)
class GameEvidence:
    source_id: str
    game_id: str
    completed_at: str
    available_at: str
    points_for: int
    points_against: int
    conference: bool


@dataclass(frozen=True)
class Summary:
    status: Literal["ok", "no_evidence"]
    games: int
    wins: int | None
    losses: int | None
    source_ids: tuple[str, ...]


def summarize(games: list[GameEvidence]) -> Summary:
    if not games:
        return Summary("no_evidence", 0, None, None, ())
    wins = sum(game.points_for > game.points_against for game in games)
    return Summary("ok", len(games), wins, len(games) - wins, tuple(game.source_id for game in games))


class EvidenceStore:
    def __init__(self, db: sqlite3.Connection, games: list[FixtureGame]) -> None:
        self.db = db
        db.create_function("valid_source_id", 1, valid_source_id, deterministic=True)
        db.create_function(
            "is_canonical_utc", 1,
            lambda value: isinstance(value, str) and fixture_timestamp(value) == value,
            deterministic=True,
        )
        db.execute("""
            CREATE TABLE revisions (
                -- No type affinity: a raw integer must not coerce to a text ID.
                source_id BLOB PRIMARY KEY NOT NULL CHECK (valid_source_id(source_id)),
                game_id TEXT NOT NULL, team TEXT NOT NULL,
                completed_at TEXT CHECK (completed_at IS NULL OR is_canonical_utc(completed_at)),
                available_at TEXT CHECK (available_at IS NULL OR is_canonical_utc(available_at)),
                points_for INTEGER NOT NULL, points_against INTEGER NOT NULL,
                conference INTEGER NOT NULL
            )
        """)
        db.executemany("INSERT INTO revisions VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
            game.sql_row() for game in games
        ])

    def visible_games(self, team: str, cutoff: datetime) -> list[GameEvidence]:
        """Resolve each game's latest strictly available revision before returning facts."""
        timestamp = utc_text(cutoff, fixed_width=True)
        rows = self.db.execute("""
            WITH ranked AS (
                SELECT *, RANK() OVER (
                    PARTITION BY game_id ORDER BY available_at DESC
                ) AS recency,
                COUNT(*) OVER (PARTITION BY game_id, available_at) AS same_timestamp
                FROM revisions
                WHERE team = ? AND available_at < ?
            )
            SELECT source_id, game_id, completed_at, available_at,
                   points_for, points_against, conference
            FROM ranked
            WHERE recency = 1 AND same_timestamp = 1
              AND completed_at < ? AND completed_at <= available_at
            ORDER BY completed_at DESC, game_id
        """, (team, timestamp, timestamp))
        return [
            GameEvidence(source, game, completed, available, points_for, points_against, bool(conference))
            for source, game, completed, available, points_for, points_against, conference in rows
        ]


def load_fixture() -> tuple[list[FixtureGame], list[ExpectedSource]]:
    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return (
        [FixtureGame(**game) for game in document["games"]],
        [ExpectedSource(**label) for label in document["expected"]],
    )


@contextmanager
def fixture_store() -> Iterator[EvidenceStore]:
    games, _ = load_fixture()
    with open_store(games) as store:
        yield store


@contextmanager
def open_store(games: list[FixtureGame]) -> Iterator[EvidenceStore]:
    db = sqlite3.connect(":memory:")
    try:
        yield EvidenceStore(db, games)
    finally:
        db.close()


@dataclass(frozen=True)
class TeamBrief:
    team: str
    form: Summary
    conference: Summary
    non_conference: Summary
    evidence: list[GameEvidence]


def team_brief(store: EvidenceStore, team: str, cutoff: datetime) -> TeamBrief:
    games = store.visible_games(team, cutoff)
    return TeamBrief(
        team=team,
        form=summarize(games[:FORM_LIMIT]),
        conference=summarize([game for game in games if game.conference]),
        non_conference=summarize([game for game in games if not game.conference]),
        evidence=games,
    )


def compare() -> dict[str, object]:
    """Score source selection against hand-authored labels at scheduled tipoff."""
    games, labels = load_fixture()
    cutoff = parse_utc(TIPOFF_TEXT)
    day = cutoff.date().isoformat()
    baseline = {}
    # The baseline admits the whole UTC day and assumes date-only/local strings
    # belong to that day. Its selections stay inside evaluation.
    for game in sorted(games, key=lambda game: (game.available_at, game.source_id)):
        if game.available_at[:10] <= day and game.completed_at[:10] <= day:
            baseline[game.team, game.game_id] = game.source_id

    with open_store(games) as store:
        selected = {
            (team, game.game_id): game.source_id
            for team in TEAMS
            for game in store.visible_games(team, cutoff)
        }

    def score(sources: dict[tuple[str, str], str]) -> dict[str, int]:
        return {
            "correct": sum(sources.get((label.team, label.game_id)) == label.source_id for label in labels),
            "total": len(labels),
        }

    return {
        "fixture": "synthetic",
        "cutoff": TIPOFF_TEXT,
        "metric": "exact source-ID match per labeled team-game, including abstention",
        "point_in_time": score(selected),
        "date_only_latest": score(baseline),
    }

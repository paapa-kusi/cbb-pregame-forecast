"""Analyze a curated capture of official, public basketball game facts."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from statistics import mean
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from observations import verify_url

DATA = Path(__file__).resolve().parent / "data" / "field-notes.json"
WINDOW = 3
EASTERN = ZoneInfo("America/New_York")
OFFICIAL_HOSTS = {"clemsontigers.com", "lemoynedolphins.com", "theacc.com", "mcneesesports.com"}


def load_capture(path: Path = DATA) -> dict:
    capture = json.loads(path.read_text(encoding="utf-8"))
    if capture.get("schema_version") != 1:
        raise ValueError("unsupported field-notes schema")
    observed = timestamp(capture["observed_at"])
    for url in capture["sources"].values():
        if not isinstance(url, str):
            raise ValueError("field notes require official HTTPS evidence links")
        verify_url(url)
        if urlsplit(url).netloc not in OFFICIAL_HOSTS:
            raise ValueError("field notes require official HTTPS evidence links")
    seen_ids = set()
    seen_games = set()
    for row in capture["finals"]:
        day = date.fromisoformat(row["game_date"])
        game = (row["team"], day)
        points = (row["points_for"], row["points_against"])
        if (day >= observed.date() or row["id"] in seen_ids or game in seen_games
                or not all(isinstance(row[key], str) and row[key].strip() for key in ("id", "team", "opponent"))
                or row["venue"] not in {"home", "away", "neutral"}
                or any(type(value) is not int or value < 0 for value in points)
                or points[0] == points[1] or row["source"] not in capture["sources"]):
            raise ValueError(f"invalid final: {row['id']}")
        seen_ids.add(row["id"])
        seen_games.add(game)
    scheduled_ids = set()
    for event in capture["schedule"]:
        tipoff = timestamp(event["tipoff"]) if event["tipoff"] is not None else None
        day = date.fromisoformat(event["game_date_et"])
        event_id = (day, *sorted((event["away"], event["home"])))
        if ((tipoff is not None and (tipoff <= observed or tipoff.astimezone(EASTERN).date() != day))
                or day < observed.astimezone(EASTERN).date() or event_id in scheduled_ids
                or event["site"] not in {"home", "neutral"} or event["away"] == event["home"]
                or "result" in event or not event["sources"]
                or any(source not in capture["sources"] for source in event["sources"])):
            raise ValueError(f"invalid scheduled game: {event['game_date_et']}")
        scheduled_ids.add(event_id)
    historical = capture["historical"]
    cutoff = timestamp(historical["tipoff"])
    if cutoff >= observed or any(
        date.fromisoformat(row["published_on"]) >= cutoff.date() or row["source"] not in capture["sources"]
        for row in historical["pregame"]
    ) or historical["result"]["source"] not in capture["sources"]:
        raise ValueError("invalid historical evidence")
    return capture


def timestamp(value: str) -> datetime:
    if not isinstance(value, str) or len(value) != 20 or not value.endswith("Z"):
        raise ValueError("field timestamp must be UTC")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def by_team(capture: dict) -> dict:
    groups = defaultdict(list)
    for game in capture["finals"]:
        groups[game["team"]].append(game)
    return {team: sorted(rows, key=lambda row: row["game_date"]) for team, rows in sorted(groups.items())}


def margin(row: dict) -> int:
    return row["points_for"] - row["points_against"]


def summarize(rows: list[dict]) -> dict:
    wins = sum(margin(row) > 0 for row in rows)
    return {
        "games": len(rows), "wins": wins, "losses": len(rows) - wins,
        "average_margin": round(mean(map(margin, rows)), 2) if rows else None,
        "evidence_ids": [row["id"] for row in rows],
    }


def field_report(capture: dict) -> dict:
    return {
        "mode": "curated_official_source_snapshot",
        "observed_at": capture["observed_at"],
        "sources": capture["sources"],
        "historical": capture["historical"],
        "schedule": sorted(capture["schedule"], key=lambda event: (event["game_date_et"], event["tipoff"] or "ZZZ", event["home"])),
        "teams": [
            {"team": team, "overall": summarize(rows), "recent_five": summarize(rows[-5:]),
             "evidence": list(reversed(rows))}
            for team, rows in by_team(capture).items()
        ],
    }


def backtest(capture: dict) -> dict:
    """Walk forward through each team's sample; recap data is retrospective, not vintage."""
    predictions = []
    for team, rows in by_team(capture).items():
        for holdout in rows:
            prior = [row for row in rows if row["game_date"] < holdout["game_date"]]
            if len(prior) < WINDOW:
                continue
            predictions.append({
                "team": team,
                "game_date": holdout["game_date"],
                "opponent": holdout["opponent"],
                "target_id": holdout["id"],
                "source": holdout["source"],
                "actual_margin": margin(holdout),
                "rolling_three": mean(map(margin, prior[-WINDOW:])),
                "season_to_date": mean(map(margin, prior)),
                "zero_margin": 0,
                "feature_ids": [row["id"] for row in prior[-WINDOW:]],
                "season_feature_ids": [row["id"] for row in prior],
            })
    methods = ("rolling_three", "season_to_date", "zero_margin")
    return {
        "mode": "retrospective_date_ordered_backtest",
        "limit": "Current official result snapshots, not historical publication timestamps or archived revisions.",
        "actual_sample": len(predictions),
        "metric": "mean_absolute_error_points",
        "scores": {method: round(mean(abs(row["actual_margin"] - row[method]) for row in predictions), 2)
                   if predictions else None for method in methods},
        "predictions": predictions,
    }

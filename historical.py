"""Private CBBD CSV adapter and prior-day-only retrospective margin comparison."""
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from statistics import mean

EXPORTER = "https://collegebasketballdata.com/exporter/games"
TERMS = "https://collegebasketballdata.com/terms"
REQUIRED = {"Id", "StartDate", "Status", "HomeTeamId", "AwayTeamId", "HomePoints", "AwayPoints", "NeutralSite",
            "StartTimeTbd", "HomeConference", "AwayConference"}


@dataclass(frozen=True)
class Game:
    id: str
    day: date
    home: str
    away: str
    margin: int
    neutral: bool


@dataclass(frozen=True)
class Prediction:
    day: date
    actual: int
    predictions: dict


def load_exports(paths):
    seen = {}
    eligible = {}
    counts = Counter()
    exports = []
    leagues = set()
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not REQUIRED.issubset(reader.fieldnames or []) or len(reader.fieldnames) != len(set(reader.fieldnames)):
                raise ValueError("expected original CBBD /games exporter CSV header")
            total = 0
            for line, row in enumerate(reader, 2):
                total += 1
                try:
                    if None in row or any(value is None for value in row.values()) or not row["Id"].isdecimal():
                        raise ValueError("invalid row shape or ID")
                    signature = tuple(row[key] for key in sorted(REQUIRED))
                    if row["Id"] in seen:
                        if seen[row["Id"]] != signature:
                            raise ValueError("conflicting game ID across historical slices")
                        counts["identical_duplicate"] += 1
                        continue
                    seen[row["Id"]] = signature
                    if row["Status"] != "final":
                        counts["not_final"] += 1
                        continue
                    if row["StartTimeTbd"] == "true":
                        counts["tip_time_tbd"] += 1
                        continue
                    if not row["HomeConference"].strip() or not row["AwayConference"].strip():
                        counts["missing_team_conference"] += 1
                        continue
                    tip = datetime.fromisoformat(row["StartDate"].replace("Z", "+00:00"))
                    if tip.utcoffset() != timezone.utc.utcoffset(None) or row["StartTimeTbd"] != "false":
                        raise ValueError("unknown or non-UTC game time")
                    home, away = row["HomeTeamId"], row["AwayTeamId"]
                    points = int(row["HomePoints"]), int(row["AwayPoints"])
                    if not home.isdecimal() or not away.isdecimal() or home == away or points[0] == points[1]:
                        raise ValueError("invalid team or final")
                    if row["NeutralSite"] not in {"true", "false"} or any(not 0 <= score <= 999 for score in points):
                        raise ValueError("invalid score or site")
                    leagues.update((row["HomeConference"], row["AwayConference"]))
                    eligible[row["Id"]] = Game(row["Id"], tip.date(), home, away, points[0] - points[1],
                                                row["NeutralSite"] == "true")
                except (ValueError, TypeError) as error:
                    raise ValueError(f"export row {line}: {error}") from error
        if not total:
            raise ValueError("empty export")
        exports.append({"rows": total, "sha256": sha256(path.read_bytes()).hexdigest(),
                        "possibly_truncated": total >= 3000})
    return list(eligible.values()), dict(counts), exports, len(leagues)


def walk_forward(games, test_from, min_history=5):
    history = defaultdict(list)
    known_home_margins = []
    results = []
    for current_day, rows in groupby(sorted(games, key=lambda g: (g.day, g.id)), key=lambda g: g.day):
        rows = list(rows)
        for match in rows:
            home, away = history[match.home], history[match.away]
            if current_day < test_from or not known_home_margins or min(len(home), len(away)) < min_history:
                continue
            edge = mean(known_home_margins) if not match.neutral else 0.0
            form = (mean(home[-min_history:]) - mean(away[-min_history:])) / 2
            results.append(Prediction(current_day, match.margin, {
                "zero": 0.0, "home_edge": edge, "recent_margin_plus_home_edge": form + edge,
            }))
        # Identical-date games never update their own features, even across UTC tip times.
        for match in rows:
            history[match.home].append(match.margin)
            history[match.away].append(-match.margin)
            if not match.neutral:
                known_home_margins.append(match.margin)
    return results


def report(paths: list[Path], test_from: date):
    games, skipped, manifests, leagues = load_exports(paths)
    evaluated = walk_forward(games, test_from)
    if not evaluated:
        raise ValueError("no eligible held-out games; check test boundary and input coverage")
    test_count = sum(game.day >= test_from for game in games)
    aggregate = {
        method: round(mean(abs(row.predictions[method] - row.actual) for row in evaluated), 3)
        for method in evaluated[0].predictions
    }
    return {
        "mode": "retrospective_utc_date_ordered", "eligibility": "final, confirmed tip, both conference fields, five prior games per team",
        "source": EXPORTER, "source_terms": TERMS, "capture_files": manifests, "skipped": skipped,
        "eligible_games": len(games), "observed_conferences": leagues, "first_game_day": min(g.day for g in games).isoformat(),
        "last_game_day": max(g.day for g in games).isoformat(), "test_from_inclusive_utc_day": test_from.isoformat(),
        "holdout_games_available": test_count, "holdout_games_scored": len(evaluated),
        "paired_coverage_percent": round(100 * len(evaluated) / test_count, 2), "mae_points": aggregate,
        "limitations": "Prior UTC game date is not proof of original publication or finalization time. Single bounded pilot, not a national/completed-season or live accuracy claim.",
    }

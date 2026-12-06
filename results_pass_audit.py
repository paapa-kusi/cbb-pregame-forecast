"""Offline Basketball Results Pass. Emits only derived metrics and one receipt."""
from collections import Counter, defaultdict
from contextlib import closing
import csv
from datetime import date
from hashlib import sha256
from itertools import groupby
import json
import os
from pathlib import Path
import re
import sqlite3
from statistics import mean
import sys
from urllib.parse import urlsplit

import cohort
import forecasts
import historical
import observations

# Operator-supplied private data directory: --data-dir, else $CBB_PRIVATE_DATA, else ./private-data.
DATA = Path(os.environ.get("CBB_PRIVATE_DATA") or Path(__file__).resolve().parent / "private-data")
CUTOFF = observations.stamp("2026-12-06T06:38:31Z")


def safe_link(row):
    url = urlsplit(row["url"])
    if url.scheme != "https" or url.netloc != url.hostname or url.fragment or url.username:
        return None
    host = url.hostname.removeprefix("www.")
    if host == "espn.com":
        match = re.fullmatch(r"/mens-college-basketball/(?:game|boxscore|recap|gamecast)/_/gameId/(\d{9})(?:/[a-z0-9-]+)?/?", url.path)
        if match:
            return host, match[1], f"https://www.espn.com{url.path}"
        if re.fullmatch(r"/mens-college-basketball/(?:scoreboard|schedule)(?:/_/date/\d{8})?/?", url.path):
            return host, None, f"https://www.espn.com{url.path}"
    if host == "ncaa.com" and re.fullmatch(r"/(?:game/\d+|scoreboard/basketball-men/d1/(?:\d{4}/\d{2}/\d{2}|\d{4}/\d{2}/\d{2}/all-conf))/?", url.path):
        return host, url.path.split("/")[-1] if url.path.startswith("/game/") else None, f"https://www.ncaa.com{url.path}"
    if host in {"collegebasketballdata.com", "api.collegebasketballdata.com"} and url.path in {"/games", "/exporter/games"}:
        return "collegebasketballdata.com", None, f"https://{host}{url.path}"
    if host in {"clemsontigers.com", "lemoynedolphins.com", "theacc.com"} and re.fullmatch(r"/[a-zA-Z0-9/._-]+", url.path):
        if url.path.startswith(("/news/", "/sports/mens-basketball/", "/schedule.aspx")):
            suffix = "?" + url.query if re.fullmatch(r"(?:schedule=\d+|grid=true)", url.query) else ""
            return host, None, f"https://{host}{url.path}{suffix}"
    # Recognize public athletics-publisher page formats, retaining only the path.
    if re.fullmatch(r"[a-z0-9][a-z0-9-]+\.(?:com|edu|org)", host):
        box = re.fullmatch(r"/sports/mens-basketball/stats/20\d{2}(?:-\d{2})?/[a-z0-9-]+/boxscore/(\d{1,6})/?", url.path)
        schedule = re.fullmatch(r"/sports/mens-basketball/schedule(?:/season)?(?:/20\d{2}(?:-\d{2})?)?/?", url.path)
        news = re.fullmatch(r"/news/20\d{2}/\d{1,2}/\d{1,2}/(?:mens-basketball|mbb)-[a-z0-9-]+(?:\.aspx)?", url.path)
        if box or schedule or news:
            return host, box[1] if box else None, f"https://{url.netloc}{url.path}"
    return None


def pilot():
    cutoff = CUTOFF.strftime(observations.UTC)
    with closing(forecasts.open_forecasts(DATA / "observations.sqlite", read_only=True)) as db:
        db.execute("PRAGMA query_only=ON")
        report = forecasts.paired(db, clock=lambda: CUTOFF)
        # Exact scored predicate from the frozen paired report, checked against its aggregate.
        scored = list(db.execute("""
            SELECT f.game, f.issued_at, f.frozen_tipoff, f.candidate, f.home_edge, f.model_id,
                   f.schedule_receipts, f.issue_watermark, a.settled_at, a.actual_margin,
                   a.outcome_receipts, a.settlement_watermark
            FROM forecast f JOIN adjudication a ON a.game=f.game AND a.settled_at<?
            WHERE f.issued_at<? AND a.status='scored' AND NOT EXISTS (
                SELECT 1 FROM observation n WHERE n.game=f.game
                AND n.id>a.settlement_watermark AND n.observed_at<?
                AND (n.tipoff IS NOT f.frozen_tipoff OR n.status IN ('postponed','cancelled')
                  OR (n.status='final' AND (n.home_points-n.away_points<>a.actual_margin
                    OR n.observed_at<=f.frozen_tipoff))))
            ORDER BY f.game
        """, (cutoff, cutoff, cutoff)))
        assert len(scored) == report["scored"]
        keys = ("candidate", "home_edge")
        errors = [tuple(abs(row[k] - row["actual_margin"]) for k in keys) for row in scored]
        assert report["mae"] == ({k: round(mean(e[i] for e in errors), 4) for i, k in enumerate(keys)} if errors else None)
        summary = {k: report[k] for k in ("issued", "scored", "void", "requires_review", "unresolved", "mae")}
        summary.update(cutoff=cutoff, candidate_lower=sum(a < b for a, b in errors),
                       baseline_lower=sum(a > b for a, b in errors), tied=sum(a == b for a, b in errors))
        options = []
        for row in scored:
            assert row["issued_at"] < row["frozen_tipoff"] < row["settled_at"] < cutoff
            schedule, final = [], []
            for kind, field, target in (("scheduled", "schedule_receipts", schedule), ("final", "outcome_receipts", final)):
                for receipt_id in json.loads(row[field]):
                    receipt = db.execute("""
                        SELECT id, url, game, status, tipoff, observed_at, home_points,
                               away_points, state_sha256, source FROM observation WHERE id=?
                    """, (receipt_id,)).fetchone()
                    assert receipt["game"] == row["game"] and receipt["status"] == kind
                    assert receipt["tipoff"] == row["frozen_tipoff"]
                    state = [receipt[k] for k in ("tipoff", "status", "home_points", "away_points")]
                    assert sha256(json.dumps(state, separators=(",", ":")).encode()).hexdigest() == receipt["state_sha256"]
                    if kind == "scheduled":
                        assert receipt["observed_at"] < row["issued_at"] and receipt_id <= row["issue_watermark"]
                    else:
                        assert row["frozen_tipoff"] < receipt["observed_at"] < row["settled_at"]
                        assert receipt_id <= row["settlement_watermark"]
                        assert receipt["home_points"] - receipt["away_points"] == row["actual_margin"]
                    target.append((receipt, safe_link(receipt)))
            for s, sl in schedule:
                for f, fl in final:
                    if not sl or not fl or (sl[0] == fl[0] and sl[2] == fl[2]):
                        continue
                    # Prefer distinct publisher hosts, primary final, and game-specific final/schedule.
                    quality = (sl[0] != fl[0], fl[0] not in {"espn.com", "collegebasketballdata.com"},
                               bool(fl[1]), bool(sl[1]))
                    options.append((quality, row, s, sl, f, fl))
        feature_columns = {field[1] for field in db.execute("PRAGMA table_info(forecast)")}
        assert feature_columns == {"game", "issued_at", "frozen_tipoff", "candidate", "home_edge", "model_id", "schedule_receipts", "issue_watermark"}
        if not options:
            return {"aggregate": summary, "receipt_status": "No share-safe distinct source pair resolved",
                    "feature_receipt": "Unavailable in forecast schema"}
        _, row, s, sl, f, fl = max(options, key=lambda item: item[0])
        receipt = {k: row[k] for k in ("issued_at", "frozen_tipoff", "settled_at", "actual_margin", "model_id", *keys)}
        receipt.update(home_points=f["home_points"], away_points=f["away_points"],
                       public_game_id=fl[1] or sl[1],
                       candidate_error=abs(row["candidate"] - row["actual_margin"]),
                       baseline_error=abs(row["home_edge"] - row["actual_margin"]))
        if sl[0] == "gotigersgo.com" and fl[0] == "baylorbears.com" and fl[1] == "29907":
            receipt.update(designated_home="Baylor", designated_away="Memphis",
                           matchup_basis="publisher URLs; independent page check pending")
        for label, obs, link in (("schedule_receipt", s, sl), ("final_receipt", f, fl)):
            receipt[label] = {k: obs[k] for k in ("id", "observed_at", "state_sha256")} | {"url": link[2]}
        return {"aggregate": summary, "receipt": receipt, "feature_receipt": "Unavailable in forecast schema"}


def cohort_counts():
    path = DATA / "cbbd-cohort-dec04-dec23-2026.sqlite"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.row_factory = sqlite3.Row
        report = cohort.report(db, clock=lambda: CUTOFF)
    assert report["mode"] == "prospective"
    # Do not promote provider finals or recompute missing settlements.
    if report["coverage"]["scored"]:
        raise ValueError("settled source audit required")
    return {
        "cutoff": report["before_utc"],
        "declared": report["cohort_size"],
        "locked": report["coverage"]["locked"],
        "pending_final": report["counts"].get("pending_final", 0),
        "skipped": report["counts"].get("skipped", 0),
        "not_locked": report["counts"].get("not_locked", 0),
        "official_settled_pairs": 0,
        "paired_mae": None,
        "sample_target_met": report["sample_target_met"],
    }


def documented_example_id(path):
    # A public spot-check named in data/README.md, chosen independently of errors.
    with path.open(encoding="utf-8-sig", newline="") as stream:
        ids = {
            row["Id"] for row in csv.DictReader(stream)
            if row.get("HomeTeam") == "Kentucky" and row.get("AwayTeam") == "Florida"
            and row["StartDate"].startswith("2025-01-04")
            and (row["HomePoints"], row["AwayPoints"]) == ("106", "100")
        }
    return next(iter(ids)) if len(ids) == 1 else None


def retrospective():
    path = DATA / "cbbd-season-2025-capped.csv"
    split = date(2024, 12, 15)
    games, _, _, _ = historical.load_exports([path])
    incumbent = historical.walk_forward(games, split)
    actual_report = historical.report([path], split)
    documented = json.loads(Path(__file__).with_name("data").joinpath("historical-pilot-summary.json").read_text())
    example_id = documented_example_id(path)

    rating = defaultdict(float)
    played = Counter()
    home_margins = []
    paired = []
    example = None
    for day, group in groupby(sorted(games, key=lambda game: (game.day, game.id)), key=lambda game: game.day):
        games_today = list(group)
        edge = mean(home_margins) if home_margins else 0.0
        updates = defaultdict(float)
        for game in games_today:
            rolling = rating[game.home] - rating[game.away] + (0.0 if game.neutral else edge)
            if day >= split and home_margins and min(played[game.home], played[game.away]) >= 5:
                reference = incumbent[len(paired)]
                assert (reference.day, reference.actual) == (day, game.margin)
                candidate = reference.predictions["recent_margin_plus_home_edge"]
                candidate_error = abs(candidate - game.margin)
                rolling_error = abs(rolling - game.margin)
                paired.append((day, candidate_error, rolling_error))
                if game.id == example_id:
                    example = {
                        "utc_day": day.isoformat(), "home": "Kentucky", "away": "Florida",
                        "home_points": 106, "away_points": 100, "actual_margin": game.margin,
                        "candidate_margin": round(candidate, 6), "rolling_margin": round(rolling, 6),
                        "candidate_error": round(candidate_error, 6), "rolling_error": round(rolling_error, 6),
                    }
            step = 0.10 * (game.margin - rolling)
            updates[game.home] += step
            updates[game.away] -= step

        for team, increment in updates.items():
            rating[team] += increment
        for game in games_today:
            played.update((game.home, game.away))
            if not game.neutral:
                home_margins.append(game.margin)

    assert len(paired) == len(incumbent) == actual_report["holdout_games_scored"]
    return {
        "eligible": len(games), "observed_conferences": actual_report["observed_conferences"],
        "capture_rows": actual_report["capture_files"][0]["rows"],
        "first_utc_day": actual_report["first_game_day"], "last_utc_day": actual_report["last_game_day"],
        "test_from_inclusive_utc_day": split.isoformat(), "last_training_day": max(g.day for g in games if g.day < split).isoformat(),
        "first_scored_day": paired[0][0].isoformat(), "last_scored_day": paired[-1][0].isoformat(),
        "n": len(paired), "candidate_mae": round(mean(row[1] for row in paired), 6),
        "rolling_mae": round(mean(row[2] for row in paired), 6),
        "paired_delta_candidate_minus_rolling": round(mean(row[1] - row[2] for row in paired), 6),
        "incumbent_documented_aggregate_matches": actual_report == documented,
        "incumbent_documented_mae": actual_report["mae_points"],
        "skipped": actual_report["skipped"],
        "example": example,
    }


if __name__ == "__main__":
    lanes = {"pilot": pilot, "cohort": cohort_counts, "retrospective": retrospective}
    argv = sys.argv[1:]
    if len(argv) == 3 and argv[1] == "--data-dir":
        DATA, argv = Path(argv[2]), argv[:1]
    if len(argv) != 1 or argv[0] not in lanes:
        sys.exit("Usage: results_pass_audit.py [pilot|cohort|retrospective] [--data-dir DIR]")
    try:
        print(json.dumps(lanes[argv[0]](), sort_keys=True))
    except Exception as error:
        print(f"Audit stopped ({type(error).__name__}).", file=sys.stderr)
        sys.exit(1)

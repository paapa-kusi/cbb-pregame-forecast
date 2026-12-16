"""Live engine: lock forecasts before tip, settle finals, publish the season record.

    python3 -B live.py lock   --data DIR --run-id ID    # every ~30 min; idempotent
    python3 -B live.py settle --data DIR --run-id ID    # morning; idempotent
    python3 -B live.py stats  --data DIR                # rebuild site.json from the ledger

DIR is a checkout of the data branch. It holds docs/evidence/live/ledger.jsonl (append-only),
games-{M,W}.csv (finals cache) and site.json (what the homepage reads). Every pre-tip
claim is checked against the git commit time of the row that carries it (whole seconds).
"""

import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from benchmarks.ncaa_ablations import FROZEN
import espn
from ncaa_walkforward import Game, _days, _elo_margins, _ordered
import odds_api

EASTERN = ZoneInfo("America/New_York")
LEAGUES = ("M", "W")
LEDGER = Path("docs/evidence/live/ledger.jsonl")
SITE = Path("docs/evidence/live/site.json")
PARAMS = Path(__file__).with_name("model_params.json")
MODEL_ID = "efficiency-v5.1"   # bump when model_params.json changes after launch
LEGACY_MODEL = "elo-4day-legacy"      # the retired pipeline's rows; never in the headline
LOCK_WINDOW = timedelta(hours=18)    # wider than worst-case cron jitter
MIN_LEAD = timedelta(minutes=10)     # a lock must be able to land before tip
VOID_AFTER = timedelta(days=5)
MIN_TEAM_GAMES = 15                  # a rated team has this many games in the current or prior season;
                                     # others (non-D1 opponents) are skipped, not guessed
# Nov 8 - Mar 15, ESPN finals 2023-26 show neither league idle two days running except over this break.
# Postseason and preseason gaps are normal, so an empty slate is only a failure inside that window.
HOLIDAY_BREAK = {(12, 23), (12, 24), (12, 25)}
RECENT = 12


class EmptySlate(RuntimeError):
    """The slate is empty or unlocked on an active day; the job must not exit green."""


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def eastern_day(moment):
    return moment.astimezone(EASTERN).date()


# ---------------------------------------------------------------- ledger files

def read_rows(path):
    if not path.exists():
        return []
    text = path.read_text()
    if text and not text.endswith("\n"):
        raise ValueError("incomplete ledger line")
    return [upgrade(json.loads(line)) for line in text.splitlines()]


def superseded(lock, row):
    """A retired-model lock gives way to a current lock for the same open game; one result closes it."""
    return lock["model"] == LEGACY_MODEL and row.get("model") != LEGACY_MODEL


def upgrade(row):
    """View the retired DunkAPI pipeline's rows (4-day cold-start Elo) in the current schema."""
    if row.get("kind") == "settlement" and "settled_at" not in row:
        return {**row, "settled_at": row["recorded_at"]}
    if row.get("kind") == "lock" and "scheduled_tip" in row:
        return {**row, "tip": row["scheduled_tip"], "locked_at": row["recorded_at"], "margin": float(row["elo"]),
                "win_prob": None, "model": LEGACY_MODEL, "market_margin": None, "neutral": row["home_edge"] == 0,
                "home_name": str(row["home"]), "away_name": str(row["away"])}
    return row


def append_rows(path, rows):
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    prior = path.read_bytes() if path.exists() else b""
    with NamedTemporaryFile(dir=path.parent, delete=False) as scratch:
        temporary = Path(scratch.name)
        try:
            scratch.write(prior)
            for row in rows:
                scratch.write((json.dumps(row, allow_nan=False, sort_keys=True) + "\n").encode())
            scratch.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def ledger_state(rows):
    """Locks, latest lines, settled/void keys. Rejects out-of-order or duplicate events."""
    locks, lines, closed = {}, {}, {}
    for row in rows:
        key = (row["league"], row["game"])
        if row["kind"] == "lock" and key not in closed and (key not in locks or superseded(locks[key], row)):
            locks[key] = row
            lines.pop(key, None)     # CLV starts at the lock that is scored
        elif row["kind"] == "line" and key in locks and key not in closed:
            lines.setdefault(key, []).append(row)
        elif row["kind"] in ("settlement", "void") and key in locks and key not in closed:
            closed[key] = row
        else:
            raise ValueError(f"invalid ledger event sequence at {row['kind']} {key}")
    return locks, lines, closed


# ---------------------------------------------------------------- finals cache

FIRST_SEASON = 2020   # the model's prior chain reaches six seasons back; this covers it with margin
COLUMNS = ("game", "day", "home", "away", "neutral", "home_score", "away_score")


def read_games(path):
    if not path.exists():
        return {}
    games = {}
    for line in path.read_text().splitlines():
        game, day, home, away, neutral, home_score, away_score = line.split(",")
        games[game] = {"game": game, "day": int(day), "home": int(home), "away": int(away),
                       "neutral": neutral == "1", "home_score": int(home_score), "away_score": int(away_score)}
    return games


def refresh_games(data, league, today, fetch_range=espn.fetch_range):
    """Every ESPN final since FIRST_SEASON, topped up (last 4 days re-read) on each run."""
    path = data / f"games-{league}.csv"
    cache = read_games(path)
    if cache:
        start = date.fromordinal(max(row["day"] for row in cache.values())) - timedelta(days=4)
    else:
        start = espn.season_start(FIRST_SEASON)
    for row in fetch_range(league, start, today):
        if row["status"] == "final":
            cache[row["game"]] = {
                "game": row["game"], "day": eastern_day(espn.parse_tip(row["tip"])).toordinal(),
                "home": row["home"], "away": row["away"], "neutral": row["neutral"],
                "home_score": row["home_score"], "away_score": row["away_score"]}
    ordered = sorted(cache.values(), key=lambda row: (row["day"], int(row["game"])))
    body = "".join(",".join(str(int(row[c]) if c == "neutral" else row[c]) for c in COLUMNS) + "\n"
                   for row in ordered)
    if not path.exists() or path.read_text() != body:
        path.write_text(body)
    unique, seen = [], set()
    for row in ordered:     # the model needs one game per pair per day; ESPN sometimes lists two
        pair_day = (row["day"], min(row["home"], row["away"]), max(row["home"], row["away"]))
        if pair_day not in seen:
            seen.add(pair_day)
            unique.append({**row, "season": espn.season_of(date.fromordinal(row["day"]))})
    return unique


# ---------------------------------------------------------------- the model

def load_forecaster():
    import efficiency_model
    params = json.loads(PARAMS.read_text())

    def forecast(league, history, targets):
        return efficiency_model.fit_predict(history, targets, params[league]["params"])

    def fingerprint(league):
        return hashlib.sha256(json.dumps(params[league]["params"], sort_keys=True).encode()).hexdigest()[:12]

    return forecast, fingerprint, MODEL_ID


def season_counts(history):
    counts = {}
    for row in history:
        for team in (row["home"], row["away"]):
            counts[(row["season"], team)] = counts.get((row["season"], team), 0) + 1
    return counts


def rated(counts, team, season):
    return max(counts.get((season, team), 0), counts.get((season - 1, team), 0)) >= MIN_TEAM_GAMES


def elo_home_margins(league, games):
    """The frozen Elo baseline, walk-forward by day: a home-minus-away margin for each row of `games`.

    A row's margin uses only earlier days, so an unplayed target can carry a 0-0 placeholder.
    """
    oriented = [(row["home"] < row["away"], row) for row in games]
    built = [Game(int(r["season"]), int(r["day"]), int(min(r["home"], r["away"])), int(max(r["home"], r["away"])),
                  0 if r["neutral"] else (1 if low_home else -1),
                  int(r["home_score"] if low_home else r["away_score"]),
                  int(r["away_score"] if low_home else r["home_score"]), None, None) for low_home, r in oriented]
    ordered = _ordered(built)
    params = FROZEN[league]
    by_key = {g.key: m for g, m in zip(ordered, _elo_margins(_days(ordered), params.elo_k, params.elo_carry))}
    return [by_key[g.key] if low_home else -by_key[g.key] for (low_home, _), g in zip(oriented, built)]


def lock_forecasts(league, schedule, history, locks, now, forecast):
    """Forecast every un-locked scheduled game tipping inside the lock window."""
    played = {}     # per game day, from strictly earlier days, as in feed_walkforward.py
    fresh, skipped = [], {"unrated": 0, "too_late": 0, "time_tbd": 0}
    for game in schedule:
        tip = espn.parse_tip(game["tip"])
        if game["status"] != "scheduled" or (league, game["game"]) in locks or tip > now + LOCK_WINDOW:
            continue
        day = eastern_day(tip)
        if day not in played:
            played[day] = season_counts([row for row in history if row["day"] < day.toordinal()])
        if not game.get("tip_known", True):
            skipped["time_tbd"] += 1
        elif tip < now + MIN_LEAD:
            skipped["too_late"] += 1
        elif not all(rated(played[day], team, espn.season_of(day)) for team in (game["home"], game["away"])):
            skipped["unrated"] += 1
        else:
            fresh.append(game)
    rows = []
    for day in sorted({eastern_day(espn.parse_tip(g["tip"])) for g in fresh}):
        todays = [g for g in fresh if eastern_day(espn.parse_tip(g["tip"])) == day]
        prior = [row for row in history if row["day"] < day.toordinal()]
        targets = [{"season": espn.season_of(day), "day": day.toordinal(), "home": g["home"],
                    "away": g["away"], "neutral": g["neutral"]} for g in todays]
        # Elo for the same games from the same history; a pair listed twice shares one baseline.
        pairs = {frozenset((t["home"], t["away"])): {**t, "home_score": 0, "away_score": 0} for t in targets}
        margins = elo_home_margins(league, prior + list(pairs.values()))[len(prior):]
        elo = {pair_: (row["home"], margin) for (pair_, row), margin in zip(pairs.items(), margins)}
        for game, result in zip(todays, forecast(league, prior, targets), strict=True):
            elo_home, elo_margin = elo[frozenset((game["home"], game["away"]))]
            rows.append({
                "kind": "lock", "league": league, "game": game["game"], "tip": game["tip"],
                "home": game["home"], "away": game["away"], "home_name": game["home_name"],
                "away_name": game["away_name"], "neutral": game["neutral"],
                "margin": round(float(result.margin), 3), "total": round(float(result.total), 3),
                "win_prob": round(float(result.win_prob_home), 4),
                "elo_margin": round(elo_margin if elo_home == game["home"] else -elo_margin, 3),
                "market_margin": game.get("market_margin"),
                "market_provider": game.get("market_provider"),
                # why there is no line at lock: no_line (none usable), unmatched, api_error or not_polled
                "market_status": None if game.get("market_margin") is not None else game.get("market_status", "no_line")})
            if "market_seen_at" in game:        # a line read on an earlier poll than this lock
                rows[-1]["market_seen_at"] = game["market_seen_at"]
    return rows, skipped


def as_locked(lock, game):
    """A later feed row read in the lock's home/away orientation, or None if the teams changed."""
    if (game["home"], game["away"]) == (lock["home"], lock["away"]):
        return game
    if (game["home"], game["away"]) != (lock["away"], lock["home"]):
        return None
    flipped = {**game, "home": game["away"], "away": game["home"],
               "home_score": game.get("away_score"), "away_score": game.get("home_score")}
    for key in ("market_margin", "market_open_margin"):
        if flipped.get(key) is not None:
            flipped[key] = -flipped[key]
    return flipped


def line_rows(league, schedule, locks, lines, closed, now):
    """Each change ESPN shows for a locked game: the pre-tip line, and the tip time itself."""
    rows = []
    for game in schedule:
        key = (league, game["game"])
        if key not in locks or key in closed:
            continue
        game = as_locked(locks[key], game)
        if game is None or not game.get("tip_known", True):
            continue
        seen = lines.get(key, [])
        moved = game["tip"] != (seen[-1].get("tip", locks[key]["tip"]) if seen else locks[key]["tip"])
        price = game.get("market_margin")
        if game["status"] != "scheduled" or espn.parse_tip(game["tip"]) <= now:
            price = None                                   # not a pre-tip line
        priced = [row["market_margin"] for row in seen if row["market_margin"] is not None]
        if moved or (price is not None and (not priced or priced[-1] != price)):
            rows.append({"kind": "line", "league": league, "game": game["game"], "tip": game["tip"],
                         "market_margin": price,
                         "market_open_margin": None if price is None else game.get("market_open_margin"),
                         "market_total": None if price is None else game.get("market_total"),
                         "market_provider": None if price is None else game.get("market_provider")})
            if price is not None and "market_seen_at" in game:
                rows[-1]["seen_at"] = game["market_seen_at"]    # when the line was read, not when it was written
    return rows


def check_active_day(today, schedules):
    month_day = (today.month, today.day)
    if (month_day >= (11, 8) or month_day <= (3, 15)) and month_day not in HOLIDAY_BREAK:
        for league in LEAGUES:
            if not schedules[league]:
                raise EmptySlate(f"ESPN lists no {league} games for today or tomorrow in the regular season")


def add_women_lines(data, schedule, now, key, fetch):
    """Fill women's spreads from The Odds API for games inside the lock window, within the poll budget.

    Lines read on the last poll are kept with their read time and reused until the next poll is due.
    A game in the window left without a line gets the reason as `market_status`. Returns the run's report."""
    path = data / odds_api.POLL_LOG
    log = json.loads(path.read_text()) if path.exists() else []
    if isinstance(log, list):       # the earlier shape: poll times only
        log = {"polls": log, "quotes": {}}
    upcoming = {g["game"]: g for g in schedule
                if g["status"] == "scheduled" and "market_margin" not in g and now < espn.parse_tip(g["tip"])}
    bare = [g for g in upcoming.values() if espn.parse_tip(g["tip"]) <= now + LOCK_WINDOW]
    report, status, missed = {"result": "skipped: no game needs a line"}, None, set()
    if bare and not (key and odds_api.may_poll(log["polls"], now)):
        report, status = {"result": "skipped: " + ("poll budget" if key else "no key")}, "not_polled"
    elif bare:
        log["polls"] = log["polls"][-50:] + [iso(now)]
        try:
            events, left = fetch(key, "W")
        except RuntimeError as error:
            print(f"::warning::{error}", file=sys.stderr)
            report, status = {"result": str(error)}, "api_error"
        else:
            margins, missed = odds_api.home_margins(events, schedule, now), odds_api.near_misses(events, bare, now)
            log["quotes"] = {game: {"margin": margin, **{f: upcoming[game][f] for f in ("home", "away", "tip")},
                                    "updated": iso(updated), "seen_at": iso(now)}
                             for game, (margin, updated) in margins.items() if game in upcoming}
            report = {"result": "ok", "events": len(events), "matched": len(margins), "credits_left": left}
            status, bad = "no_line", odds_api.malformed(events, now)
            if bad:     # a line may have been in what could not be read
                status, report["malformed_events"] = "api_error", bad
        path.write_text(json.dumps(log) + "\n")
    for game in bare:
        game["market_status"] = "unmatched" if game["game"] in missed else status
    for game_id, quote in log["quotes"].items():
        game = upcoming.get(game_id)
        if (game and all(game[f] == quote[f] for f in ("home", "away", "tip"))
                and now - espn.parse_tip(quote["seen_at"]) <= odds_api.MIN_GAP
                and now - espn.parse_tip(quote["updated"]) <= odds_api.MAX_QUOTE_AGE):
            game.update(market_margin=quote["margin"], market_open_margin=None, market_total=None,
                        market_provider="The Odds API consensus", market_seen_at=quote["seen_at"])
    return report


def run_lock(data, run_id, *, now=now_utc, fetch_range=espn.fetch_range, forecaster=None,
             odds_key=os.environ.get("ODDS_API_KEY"), odds_fetch=odds_api.fetch):
    forecast, fingerprint, model_id = forecaster or load_forecaster()
    moment = now()
    today = eastern_day(moment)
    path = data / LEDGER
    locks, lines, closed = ledger_state(read_rows(path))
    out, report, schedules = [], {}, {}
    for league in LEAGUES:
        history = refresh_games(data, league, today, fetch_range)
        schedule = schedules[league] = fetch_range(league, today, today + timedelta(days=1))
        extra = add_women_lines(data, schedule, moment, odds_key, odds_fetch) if league == "W" else None
        taken = {k: v for k, v in locks.items() if k in closed or v.get("model") != LEGACY_MODEL}
        fresh, skipped = lock_forecasts(league, schedule, history, taken, moment, forecast)
        for row in fresh:
            row.update(model=model_id, params=fingerprint(league), locked_at=iso(moment), run_id=run_id)
        known = {**locks, **{(league, row["game"]): row for row in fresh}}
        moved = line_rows(league, schedule, known, lines, closed, moment)
        for row in moved:
            row.setdefault("seen_at", iso(moment))
            row["run_id"] = run_id
        out += fresh + moved
        report[league] = {"new_locks": len(fresh), "line_updates": len(moved), "skipped": skipped,
                          "scheduled_listed": sum(g["status"] == "scheduled" for g in schedule)}
        if extra:
            report[league]["odds_api"] = extra
    append_rows(path, out)
    write_site(data, moment, model_id)
    check_active_day(today, schedules)
    return report


# ---------------------------------------------------------------- settlement

def settle_rows(league, locks, claims, closed, fetched, now, run_id):
    rows, unresolved = [], []
    for key, lock in locks.items():
        if key[0] != league or key in closed:
            continue
        tip, game = espn.parse_tip(lock["tip"]), fetched.get(key[1])
        if game and game["status"] == "final":
            final = as_locked(lock, game)
            if final is None:
                rows.append(void(lock, "teams_changed", now, run_id))
            else:                    # ESPN's final carries the tip the closing line is measured against
                lines = proven_lines(claims[key], espn.parse_tip(final["tip"])) if key in claims else []
                rows.append(settlement(lock, lines, final, now, run_id))
        elif game and game["status"] == "void":
            rows.append(void(lock, game["status_code"].removeprefix("STATUS_").lower(), now, run_id))
        elif now - tip > VOID_AFTER:
            unresolved.append(key)
            rows.append(void(lock, "unresolved_after_5_days", now, run_id))
    return rows, unresolved


def proven_lines(claim, tip):
    """The claim's priced rows both seen and committed before `tip`."""
    return [row for row, committed in claim["lines"]
            if row["market_margin"] is not None and whole_second(row["seen_at"]) <= committed < tip]


def market_prices(lock, pre):
    """(entry, close) home-minus-away from proven pre-tip lines: at lock or the first later one, and the last."""
    entry = lock["market_margin"] if lock["market_margin"] is not None else (pre[0]["market_margin"] if pre else None)
    return entry, pre[-1]["market_margin"] if pre else lock["market_margin"]


def settlement(lock, line_history, final, now, run_id):
    entry, closing = market_prices(lock, line_history)
    actual = final["home_score"] - final["away_score"]

    def signed(forecast):       # forecast minus actual, home-minus-away: the sign is the direction of the bias
        return None if forecast is None else round(forecast - actual, 3)

    legacy = lock["model"] == LEGACY_MODEL      # its forecast is the old Elo's, so it is not a model error
    return {"kind": "settlement", "league": lock["league"], "game": lock["game"], "model": lock["model"],
            "home_score": final["home_score"], "away_score": final["away_score"], "actual_margin": actual,
            "market_entry": entry, "market_close": closing,
            "model_signed_error": None if legacy else signed(lock["margin"]),
            "elo_signed_error": signed(lock["margin"] if legacy else lock.get("elo_margin")),
            "market_signed_error": signed(closing), "tip": final["tip"], "settled_at": iso(now), "run_id": run_id}


def void(lock, reason, now, run_id):
    return {"kind": "void", "league": lock["league"], "game": lock["game"], "reason": reason,
            "settled_at": iso(now), "run_id": run_id}


def run_settle(data, run_id, *, now=now_utc, fetch_range=espn.fetch_range, model_id=None):
    model_id = model_id or MODEL_ID
    moment = now()
    today = eastern_day(moment)
    path = data / LEDGER
    locks, _, closed = ledger_state(read_rows(path))
    claims = verify(data) or {}
    rows, report, unresolved = [], {}, []
    for league in LEAGUES:
        refresh_games(data, league, today, fetch_range)
        pending = {k: v for k, v in locks.items() if k[0] == league and k not in closed}
        days = {eastern_day(espn.parse_tip(v["tip"])) + timedelta(days=d) for v in pending.values() for d in (0, 1)}
        days |= {today - timedelta(days=n) for n in range(4)}
        start, end = min(days), min(max(days), today)
        fetched = {g["game"]: g for g in fetch_range(league, start, end)}
        new, stuck = settle_rows(league, locks, claims, closed, fetched, moment, run_id)
        rows += new
        unresolved += stuck
        report[league] = {"settled": sum(r["kind"] == "settlement" for r in new),
                          "voided": sum(r["kind"] == "void" for r in new), "pending_before": len(pending)}
    append_rows(path, rows)
    write_site(data, moment, model_id)
    if unresolved:
        raise EmptySlate(f"{len(unresolved)} locks had no final after {VOID_AFTER.days} days and were voided: {unresolved}")
    return report


# ---------------------------------------------------------------- verification

def committed_rows(data):
    """Each ledger row with the whole-second git commit time that first carried it."""
    git = ("git", "-C", str(data))
    try:
        log = subprocess.check_output((*git, "log", "--first-parent", "--reverse", "--format=%H %ct", "--", str(LEDGER)),
                                      text=True, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        return None
    on_disk = (data / LEDGER).read_text().splitlines() if (data / LEDGER).exists() else []
    previous, out = [], []
    for entry in log.splitlines():
        sha, when = entry.split(" ", 1)
        lines = subprocess.check_output((*git, "show", f"{sha}:{LEDGER}"), text=True).splitlines()
        if lines[:len(previous)] != previous:
            raise ValueError("ledger history rewrote existing rows")
        committed = datetime.fromtimestamp(int(when), timezone.utc)   # %cI's "Z" breaks Python 3.10
        out += [(upgrade(json.loads(line)), sha, committed) for line in lines[len(previous):]]
        previous = lines
    if on_disk[:len(previous)] != previous:
        raise ValueError("working ledger differs from the committed rows")
    return out


def whole_second(text):
    return espn.parse_tip(text[:19] + "Z") if "." in text else espn.parse_tip(text)


def verify(data):
    """Map game -> what its commits prove. A claim holds only if its own commit proves it.

    "tip" is ESPN's latest word on the game's tip, so moved games are judged by when they were played.
    """
    rows = committed_rows(data)
    if rows is None:
        return None
    ok = {}
    for row, sha, committed in rows:
        key = (row["league"], row["game"])
        if row["kind"] == "lock":
            ok[key] = {"sha": sha, "committed": committed, "listed": espn.parse_tip(row["tip"]),
                       "tip": espn.parse_tip(row["tip"]), "lines": [], "settled": None,
                       "stamped": whole_second(row["locked_at"]) <= committed}
        elif row["kind"] in ("line", "settlement") and key in ok:
            if row.get("tip"):
                ok[key]["tip"] = espn.parse_tip(row["tip"])
            if row["kind"] == "line":
                ok[key]["lines"].append((row, committed))
            else:
                ok[key]["settled"] = (whole_second(row["settled_at"]), committed)
    for claim in ok.values():       # a forecast must precede both the tip it was made for and the latest one
        claim["lock"] = claim["stamped"] and claim["committed"] < min(claim["listed"], claim["tip"])
        claim["settlement"] = None
        if claim["settled"]:
            settled_at, committed = claim["settled"]
            claim["settlement"] = claim["tip"] < settled_at <= committed
    return ok


# ---------------------------------------------------------------- the season record

def mean(values):
    return sum(values) / len(values) if values else None


def bootstrap_gap(gaps, seed=5, rounds=2000):
    if len(gaps) < 10:
        return None
    rng = random.Random(seed)
    means = sorted(mean([rng.choice(gaps) for _ in gaps]) for _ in range(rounds))
    return [round(means[int(rounds * 0.025)], 3), round(means[int(rounds * 0.975) - 1], 3)]


def pair(lock, settled, line_history):
    """Score one settled game. `line_history` holds only lines their commits prove were seen before tip."""
    actual = settled["actual_margin"]
    error = lock["margin"] - actual
    entry, market = market_prices(lock, line_history)
    row = {"error": abs(error), "signed": error, "sq": error * error, "win_hit": (lock["margin"] > 0) == (actual > 0),
           "brier": (lock["win_prob"] - (1.0 if actual > 0 else 0.0)) ** 2}
    if lock.get("elo_margin") is not None:
        row.update(elo_error=abs(lock["elo_margin"] - actual), elo_signed=lock["elo_margin"] - actual)
    if market is not None:
        source = (line_history[-1] if line_history else lock).get("market_provider") or "unknown"
        row.update(market_error=abs(market - actual), market_signed=market - actual, provider=source)
        side = lock["margin"] - market          # against the closing spread
        if side:
            cover = actual - market
            row["ats"] = "push" if cover == 0 else ("win" if (cover > 0) == (side > 0) else "loss")
    if market is not None and entry is not None and lock["margin"] != entry:
        row["clv"] = (market - entry) * (1 if lock["margin"] > entry else -1)   # the side taken at entry
    return row


def league_record(pairs):
    versus = [p for p in pairs if "market_error" in p]
    record = {"settled": len(pairs), "mae": mean([p["error"] for p in pairs]),
              "rmse": math.sqrt(mean([p["sq"] for p in pairs])) if pairs else None,
              "win_accuracy": mean([p["win_hit"] for p in pairs]), "brier": mean([p["brier"] for p in pairs])}
    paired = [p for p in pairs if "elo_error" in p]
    record["versus_elo"] = {"games": len(paired), "model_mae": mean([p["error"] for p in paired]),
                            "elo_mae": mean([p["elo_error"] for p in paired])}
    record["bias"] = {"model": mean([p["signed"] for p in pairs]), "elo": mean([p["elo_signed"] for p in paired]),
                      "market": mean([p["market_signed"] for p in versus])}
    ats = [p["ats"] for p in versus if "ats" in p]
    clv = [p["clv"] for p in versus if "clv" in p]
    record["versus_market"] = {
        "games": len(versus), "providers": dict(Counter(p["provider"] for p in versus)), "model_mae": mean([p["error"] for p in versus]),
        "market_mae": mean([p["market_error"] for p in versus]),
        "gap_ci95": bootstrap_gap([p["error"] - p["market_error"] for p in versus]),
        "ats": {k: ats.count(k) for k in ("win", "loss", "push")}, "clv_mean": mean(clv), "clv_games": len(clv)}
    return record


def build_site(data, moment, model):
    rows = read_rows(data / LEDGER)
    locks, _, closed = ledger_state(rows)
    proof = verify(data)
    season = espn.season_of(eastern_day(moment))
    leagues, recent, slate, unverified = {}, [], [], 0
    for league in LEAGUES:
        pairs, voids, pending = [], 0, 0
        for key, lock in locks.items():
            if key[0] != league or lock.get("model") != model:
                continue
            if espn.season_of(eastern_day(espn.parse_tip(lock["tip"]))) != season:
                continue                              # the headline is this season's record
            row = closed.get(key)
            if row is not None and row["kind"] == "void":
                voids += 1
                continue
            claim = (proof or {}).get(key)            # no git history proves nothing
            if not (claim and claim["lock"] and (row is None or claim["settlement"])):
                unverified += 1
                continue
            proven = proven_lines(claim, claim["tip"])
            if row is None:
                pending += 1
                if claim["tip"] > moment:            # games under way are not forecasts to show
                    slate.append({**slate_row(lock, proven), "tip": iso(claim["tip"])})
            else:
                result = pair(lock, row, proven)
                pairs.append(result)
                recent.append({**slate_row(lock, proven), "tip": iso(claim["tip"]), "home_score": row["home_score"],
                               "away_score": row["away_score"], "error": round(result["error"], 1),
                               "ats": result.get("ats"), "settled_at": row["settled_at"]})
        leagues[league] = {**league_record(pairs), "pending": pending, "voided": voids}
    recent.sort(key=lambda r: r["settled_at"], reverse=True)
    slate.sort(key=lambda r: (r["tip"], r["league"], r["game"]))
    latest = max((r.get("settled_at") or r.get("locked_at") or r.get("seen_at", "") for r in rows), default=None)
    results = Path(__file__).with_name("model_results.json")
    return {"model": model, "as_of": latest, "backtest": json.loads(results.read_text()) if results.exists() else None, "leagues": leagues, "slate": slate, "recent": recent[:RECENT],
            "unverified_pairs": unverified, "verification": "git" if proof is not None else "unavailable"}


def slate_row(lock, line_history):
    shown = line_history[-1] if line_history else lock
    market = shown["market_margin"]
    return {"league": lock["league"], "game": lock["game"], "tip": lock["tip"], "home": lock["home_name"],
            "away": lock["away_name"], "neutral": lock["neutral"], "model_margin": lock["margin"],
            "win_prob": lock["win_prob"], "market_margin": market,
            "market_provider": None if market is None else shown.get("market_provider"),
            "market_status": None if market is not None else lock.get("market_status"),
            "edge": None if market is None else round(lock["margin"] - market, 1)}


def write_site(data, moment, model):
    body = json.dumps(build_site(data, moment, model), indent=1, sort_keys=True) + "\n"
    path = data / SITE
    if not path.exists() or path.read_text() != body:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)


# ---------------------------------------------------------------- CLI

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("lock", "settle", "stats"))
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", "local"))
    args = parser.parse_args(argv)
    try:
        if args.command == "stats":
            write_site(args.data, now_utc(), MODEL_ID)
            report = json.loads((args.data / SITE).read_text())["leagues"]
        else:
            report = (run_lock if args.command == "lock" else run_settle)(args.data, args.run_id)
    except EmptySlate as error:
        print(f"FAILED: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # a scheduled job must never exit green on a swallowed failure
        print(f"FAILED: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

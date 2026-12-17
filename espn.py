"""ESPN public scoreboard intake: schedule, tip time, final score, pre-tip spread.

Endpoint (undocumented, free): site.api.espn.com/apis/site/v2/sports/basketball/
{mens,womens}-college-basketball/scoreboard?dates=YYYYMMDD&groups=50. ESPN keys the
scoreboard by Eastern date. Spreads come from the odds block (DraftKings). The
women's scoreboard carries no odds; odds_api.py fills some women's lines.

Failures are loud: HTTP errors, malformed JSON and unparseable events raise.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
import time
import urllib.error
import urllib.request

LEAGUES = {"M": "mens-college-basketball", "W": "womens-college-basketball"}
_URL = ("https://site.api.espn.com/apis/site/v2/sports/basketball/{sport}/scoreboard"
        "?dates={day}&groups=50&limit=400")
_MAX_BODY = 8 * 1024 * 1024

_STATUS = {
    "STATUS_SCHEDULED": "scheduled", "STATUS_FINAL": "final", "STATUS_FULL_TIME": "final",
    "STATUS_POSTPONED": "void", "STATUS_CANCELED": "void", "STATUS_CANCELLED": "void",
    "STATUS_FORFEIT": "void",
}


def _get_json(url, attempts=4):
    last = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "pregame-ledger/5"})
            with urllib.request.urlopen(request, timeout=20) as response:
                body = response.read(_MAX_BODY + 1)
            if len(body) > _MAX_BODY:
                raise ValueError("scoreboard response too large")
            return json.loads(body)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            last = error
            time.sleep(1.5 * 2 ** attempt)
    raise RuntimeError(f"ESPN scoreboard unavailable after {attempts} attempts: {last}")


def book_name(name):
    """ESPN has spelled DraftKings both ways; one book gets one name."""
    if not isinstance(name, str):
        return "unknown"
    return "DraftKings" if name.replace(" ", "").lower() == "draftkings" else name


def _line(node):
    """Parse an ESPN signed spread string such as '-1.5' / '+7.5' / 'pk'."""
    text = str(node["line"]).strip().lower()
    return 0.0 if text in ("pk", "pick", "even") else float(text)


def _market(odds):
    """Home-minus-away expected margin implied by the spread, plus provenance."""
    if not odds:
        return {}
    block = odds[0]
    try:
        node = block["pointSpread"]["home"]
        close, opened = _line(node["close"]), _line(node.get("open") or node["close"])
        total = block.get("overUnder")
        return {"market_margin": -close, "market_open_margin": -opened,
                "market_total": float(total) if total is not None else None,
                "market_provider": book_name(block.get("provider", {}).get("name", "unknown"))}
    except (KeyError, TypeError, ValueError):
        return {}


def _normalize(event, league):
    competition = event["competitions"][0]
    sides = {c["homeAway"]: c for c in competition["competitors"]}
    home, away = sides["home"], sides["away"]
    code = competition["status"]["type"]["name"] if "status" in competition else event["status"]["type"]["name"]
    status = _STATUS.get(code, "live")
    tip = datetime.strptime(competition["date"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    row = {
        "game": str(event["id"]), "league": league,
        "home": int(home["team"]["id"]), "away": int(away["team"]["id"]),
        "home_name": home["team"].get("shortDisplayName") or home["team"]["displayName"],
        "away_name": away["team"].get("shortDisplayName") or away["team"]["displayName"],
        "home_full": home["team"]["displayName"], "away_full": away["team"]["displayName"],
        "tip": tip.strftime("%Y-%m-%dT%H:%M:%SZ"), "neutral": bool(competition["neutralSite"]),
        "status": status, "status_code": code,
        "tip_known": bool(competition.get("timeValid", True)),     # False: "tip" is a midnight placeholder
    }
    if status == "final":
        scores = int(home["score"]), int(away["score"])
        if min(scores) < 0 or scores[0] == scores[1] or row["home"] == row["away"]:
            raise ValueError(f"invalid final for game {row['game']}")
        row["home_score"], row["away_score"] = scores
    row.update(_market(competition.get("odds")))
    return row


def fetch_day(league, day):
    """All D1-listed games ESPN files under one Eastern date."""
    payload = _get_json(_URL.format(sport=LEAGUES[league], day=day.strftime("%Y%m%d")))
    events = payload["events"]
    if not isinstance(events, list):
        raise ValueError("scoreboard events missing")
    games = {}
    for event in events:
        try:
            row = _normalize(event, league)
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise ValueError(f"unparseable ESPN event {event.get('id')}: {error!r}") from None
        games[row["game"]] = row
    return list(games.values())


def fetch_range(league, start, end, workers=8):
    """Games for inclusive Eastern dates, de-duplicated by game id."""
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    with ThreadPoolExecutor(workers) as pool:
        batches = list(pool.map(lambda day: fetch_day(league, day), days))
    seen = {}
    for batch in batches:
        for row in batch:
            seen[row["game"]] = row
    return list(seen.values())


def parse_tip(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def season_of(day):
    """Season label = ending year (Nov 2026 -> 2027)."""
    return day.year + (1 if day.month >= 7 else 0)


def season_start(season):
    return date(season - 1, 11, 1)

"""Optional second spread source: The Odds API (free tier, 500 credits/month, 1 credit per call).

ESPN's scoreboard has no women's lines, so women's games are polled here, sparingly: the
poll log in the data directory keeps calls MIN_GAP apart and at most MAX_PER_DAY a day,
so a month costs at most 372 of the 500 free credits.
The key comes from ODDS_API_KEY and is never written anywhere.
"""

from datetime import datetime, timedelta, timezone
import http.client
import json
import math
import re
from statistics import median
import urllib.error
import urllib.request

SPORT = {"M": "basketball_ncaab", "W": "basketball_wncaab"}
MAX_PER_DAY = 12
MIN_GAP = timedelta(hours=2)
MAX_QUOTE_AGE = timedelta(hours=12)     # a book that has not updated for longer is left out of the consensus
CLOCK_SKEW = timedelta(minutes=30)      # `now` is read when the run starts, before the fetch
POLL_LOG = "oddsapi-polls.json"


def may_poll(polls, now):
    stamps = [datetime.fromisoformat(p.replace("Z", "+00:00")) for p in polls]    # live.iso() writes "Z"
    recent = [p for p in stamps if now - p < timedelta(days=1)]
    return len(recent) < MAX_PER_DAY and (not recent or now - max(recent) >= MIN_GAP)


def fetch(key, league):
    """(events, credits left this month). Errors never carry the URL, which holds the key."""
    url = (f"https://api.the-odds-api.com/v4/sports/{SPORT[league]}/odds/"
           f"?regions=us&markets=spreads&oddsFormat=american&apiKey={key}")
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            events = json.loads(response.read(4 * 1024 * 1024))
            left = response.headers.get("x-requests-remaining")
    except urllib.error.HTTPError as error:
        left = str(error.headers.get("x-requests-remaining", "")) if error.headers else ""
        quota = f", credits left {left}" if left.isdigit() else ""
        raise RuntimeError(f"Odds API unavailable: HTTPError {error.code}{quota}") from None
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise RuntimeError(f"Odds API unavailable: {type(error).__name__}") from None
    if not isinstance(events, list):
        raise RuntimeError("Odds API returned an unexpected payload")
    return events, left


def _name(text):
    words = re.sub(r"[^a-z ]", " ", text.lower()).split()
    return {"state" if w == "st" else w for w in words}


def _same_team(odds_name, espn_name):
    a, b = _name(odds_name), _name(espn_name)
    return len(a & b) / max(len(a | b), 1) >= 0.6


def _time(text):
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError("timestamp without a zone")
    return moment


def _parse(event, now):
    """(start, home, away, [(home spread, book's update time)] still current), or None if the event is malformed."""
    try:
        start, home, away = _time(event["commence_time"]), event["home_team"], event["away_team"]
        quoted = [(o["point"], _time(m.get("last_update") or b["last_update"]))
                  for b in event.get("bookmakers", []) for m in b.get("markets", [])
                  for o in m.get("outcomes", []) if o["name"] == home]
        if (not isinstance(home, str) or not isinstance(away, str)
                or not all(type(point) in (int, float) and math.isfinite(point) for point, _ in quoted)):
            return None
        current = [(point, updated) for point, updated in quoted if -CLOCK_SKEW <= now - updated <= MAX_QUOTE_AGE]
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    return start, home, away, current


def malformed(events, now):
    return sum(_parse(event, now) is None for event in events)


def _priced(events, now):
    """The well-formed events some book currently quotes a spread for."""
    return [parsed for parsed in (_parse(event, now) for event in events) if parsed and parsed[3]]


def current_quotes(events, now):
    """The events cut to what a later run needs, in the same shape: teams, tip, and each current home
    spread with its update time. A later run reads them with the same rules, so each book ages on its own."""
    def stamp(moment):
        return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [{"commence_time": stamp(start), "home_team": home, "away_team": away, "bookmakers": [
                {"last_update": stamp(updated), "markets": [{"outcomes": [{"name": home, "point": point}]}]}
                for point, updated in quoted]}
            for start, home, away, quoted in _priced(events, now)]


def home_margins(events, schedule, now):
    """{espn game id: consensus home-minus-away margin}, matched on tip time and both team names."""
    out = {}
    for start, home, away, quoted in _priced(events, now):
        found = [g for g in schedule if _time(g["tip"]) == start
                 and _same_team(home, g["home_full"]) and _same_team(away, g["away_full"])]
        if len(found) == 1:
            out[found[0]["game"]] = -median(point for point, _ in quoted)
    return out


def near_misses(events, schedule, now):
    """Game ids where a priced event near the tip names one of the teams: a line we may have failed to match."""
    out = set()
    for start, home, away, _ in _priced(events, now):
        out.update(g["game"] for g in schedule
                   if abs(start - _time(g["tip"])) <= timedelta(hours=3)
                   and any(_same_team(name, g[side]) for name in (home, away) for side in ("home_full", "away_full")))
    return out

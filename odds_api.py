"""Optional second spread source: The Odds API (free tier, 500 credits/month, 1 credit per call).

ESPN's scoreboard has no women's lines, so women's games are polled here, sparingly: the
poll log in the data directory caps spend at MAX_PER_DAY calls and MIN_GAP between calls.
The key comes from ODDS_API_KEY and is never written anywhere.
"""

from datetime import datetime, timedelta
import json
import re
from statistics import median
import urllib.error
import urllib.request

SPORT = {"M": "basketball_ncaab", "W": "basketball_wncaab"}
MAX_PER_DAY = 6
MIN_GAP = timedelta(minutes=90)
POLL_LOG = "oddsapi-polls.json"


def may_poll(polls, now):
    stamps = [datetime.fromisoformat(p.replace("Z", "+00:00")) for p in polls]    # live.iso() writes "Z"
    recent = [p for p in stamps if now - p < timedelta(days=1)]
    return len(recent) < MAX_PER_DAY and (not recent or now - max(recent) >= MIN_GAP)


def fetch(key, league):
    url = (f"https://api.the-odds-api.com/v4/sports/{SPORT[league]}/odds/"
           f"?regions=us&markets=spreads&oddsFormat=american&apiKey={key}")
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            events = json.loads(response.read(4 * 1024 * 1024))
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        raise RuntimeError(f"Odds API unavailable: {type(error).__name__}") from None
    if not isinstance(events, list):
        raise RuntimeError("Odds API returned an unexpected payload")
    return events


def _name(text):
    words = re.sub(r"[^a-z ]", " ", text.lower()).split()
    return {"state" if w == "st" else w for w in words}


def _same_team(odds_name, espn_name):
    a, b = _name(odds_name), _name(espn_name)
    return len(a & b) / max(len(a | b), 1) >= 0.6


def home_margins(events, schedule):
    """{espn game id: consensus home-minus-away margin}, matched on tip time and both team names."""
    out = {}
    for event in events:
        spreads = []
        for book in event.get("bookmakers", []):
            for market in book.get("markets", []):
                for outcome in market.get("outcomes", []):
                    if outcome["name"] == event["home_team"]:
                        spreads.append(outcome["point"])
        if not spreads:
            continue
        found = [g for g in schedule if g["tip"] == event["commence_time"]
                 and _same_team(event["home_team"], g["home_full"]) and _same_team(event["away_team"], g["away_full"])]
        if len(found) == 1:
            out[found[0]["game"]] = -median(spreads)
    return out


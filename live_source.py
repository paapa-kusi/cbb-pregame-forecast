"""Bounded DunkAPI schedule and score intake.

Contract: https://dunkapi.com/docs/list-games
A provider final is a score report. Settlement needs independent evidence.
"""

import http.client
import json
import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

_HOST = "mcp.dunkapi.com"
_PATH = "/v1/list_games"
_LEAGUES = {"M": "ncaam", "W": "ncaaw"}
_PAGE_SIZE = 200
_REQUEST_BUDGET = 3
_MAX_BODY_BYTES = 2 * 1024 * 1024
_EASTERN = ZoneInfo("America/New_York")


def _date(value):
    if type(value) is date:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return date.fromisoformat(value)
    raise ValueError("expected a YYYY-MM-DD date")


def _tip(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
        r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:0[0-9]|1[0-9]|2[0-3]):[0-5][0-9])",
        value,
    ):
        raise ValueError("invalid scheduled tip")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def _id(value):
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,17}", value):
        return int(value)
    raise ValueError("invalid provider ID")


def _request_page(key, params):
    connection = http.client.HTTPSConnection(_HOST, timeout=10)
    try:
        connection.request(
            "POST", _PATH, json.dumps(params),
            {"Content-Type": "application/json", "x-api-key": key},
        )
        with connection.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"DunkAPI list_games returned HTTP {response.status}")
            body = response.read(_MAX_BODY_BYTES + 1)
    except (OSError, http.client.HTTPException):
        raise RuntimeError("DunkAPI list_games transport failure") from None
    finally:
        connection.close()
    if len(body) > _MAX_BODY_BYTES:
        raise ValueError("DunkAPI list_games response exceeded size limit")
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        raise ValueError("invalid DunkAPI list_games JSON") from None


def _final_scores(home, away):
    home_score, away_score = home["score"], away["score"]
    if any(type(score) is not int or score < 0 for score in (home_score, away_score)):
        raise ValueError("invalid final scores")
    if home_score == away_score:
        raise ValueError("tied final")
    return {"home_score": home_score, "away_score": away_score}


def _checked_tip(row, start, end):
    tip = _tip(row["starts_at"])
    local_day = tip.astimezone(_EASTERN).date()
    if _date(row["date"]) != local_day or not start <= local_day <= end:
        raise ValueError("game date outside requested Eastern dates or inconsistent with tip")
    return tip.isoformat().replace("+00:00", "Z")


def _normalize(row, league, start, end):
    game = str(_id(row["game_id"]))
    home, away = row["home"], row["away"]
    home_id, away_id = _id(home["team_id"]), _id(away["team_id"])
    if home_id == away_id or row.get("league", _LEAGUES[league]) != _LEAGUES[league]:
        raise ValueError("unexpected league or identical teams")
    status, neutral = row["status"], row["neutral_site"]
    if not isinstance(status, str) or not status or type(neutral) is not bool:
        raise ValueError("invalid status or neutral-site flag")
    game_row = {
        "game": game, "league": league, "home": home_id, "away": away_id,
        "scheduled_tip": _checked_tip(row, start, end),
        "status": status, "neutral": neutral,
    }
    if status == "final":
        game_row.update(_final_scores(home, away))
    return game_row


def _parse_page(payload, offset):
    if "error" in payload:
        raise ValueError("provider error envelope")
    page = payload["data"]
    rows, count, next_offset = page["games"], page["count"], page["next_offset"]
    if type(rows) is not list or type(count) is not int or count != len(rows):
        raise ValueError("invalid game page")
    if count > _PAGE_SIZE:
        raise ValueError("oversized game page")
    if next_offset is not None and (
        type(next_offset) is not int or not count or next_offset != offset + count
    ):
        raise ValueError("invalid page offset")
    return rows, next_offset


def fetch_games(key, league, start, end):
    """Fetch one league over inclusive Eastern dates, with at most three requests."""
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]+", key):
        raise ValueError("invalid DunkAPI API key")
    if league not in _LEAGUES:
        raise ValueError("league must be M or W")
    start, end = _date(start), _date(end)
    if start > end:
        raise ValueError("start must be on or before end")
    params = {"league": _LEAGUES[league], "from": start.isoformat(), "to": end.isoformat(),
              "limit": _PAGE_SIZE, "offset": 0}
    games = {}
    for _ in range(_REQUEST_BUDGET):
        payload = _request_page(key, params)
        try:
            rows, next_offset = _parse_page(payload, params["offset"])
            for row in rows:
                game = _normalize(row, league, start, end)
                if game["game"] in games:
                    raise ValueError("duplicate game")
                games[game["game"]] = game
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
            raise ValueError("invalid DunkAPI list_games payload") from None
        if next_offset is None:
            return list(games.values())
        params["offset"] = next_offset
    raise RuntimeError("DunkAPI list_games exceeded three-request budget; narrow the dates")

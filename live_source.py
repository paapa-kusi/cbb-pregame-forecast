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
_REQUEST_BUDGET = 6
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


def _normalize(row, league, start, end):
    game = str(_id(row["game_id"]))
    home, away = row["home"], row["away"]
    home_id, away_id = _id(home["team_id"]), _id(away["team_id"])
    if home_id == away_id:
        raise ValueError("home and away must be distinct")
    if row.get("league", _LEAGUES[league]) != _LEAGUES[league]:
        raise ValueError("unexpected game league")
    tip = _tip(row["starts_at"])
    local_day = tip.astimezone(_EASTERN).date()
    if _date(row["date"]) != local_day or not start <= local_day <= end:
        raise ValueError("game date outside requested Eastern dates or inconsistent with tip")
    status, neutral = row["status"], row["neutral_site"]
    if status not in ("scheduled", "final") or type(neutral) is not bool:
        raise ValueError("invalid status or neutral-site flag")
    game_row = {
        "game": game, "league": league, "home": home_id, "away": away_id,
        "scheduled_tip": tip.isoformat().replace("+00:00", "Z"),
        "status": status, "neutral": neutral,
    }
    if status == "final":
        home_score, away_score = home["score"], away["score"]
        if any(type(score) is not int or score < 0 for score in (home_score, away_score)):
            raise ValueError("invalid final scores")
        if home_score == away_score:
            raise ValueError("tied final")
        game_row.update(home_score=home_score, away_score=away_score)
    return game_row


def fetch_games(key, league, start, end):
    """Fetch one league (M/W) over inclusive Eastern calendar dates.

    Return complete pages as normalized rows in provider order. Raise on a
    malformed response or an unfinished range at the six-request limit.
    """
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]+", key):
        raise ValueError("invalid DunkAPI API key")
    if league not in ("M", "W"):
        raise ValueError("league must be M or W")
    start, end = _date(start), _date(end)
    if start > end:
        raise ValueError("start must be on or before end")

    params = {
        "league": _LEAGUES[league], "from": start.isoformat(), "to": end.isoformat(),
        "limit": _PAGE_SIZE, "offset": 0,
    }
    games, seen = [], set()
    for _ in range(_REQUEST_BUDGET):
        payload = _request_page(key, params)
        try:
            if "error" in payload:
                raise ValueError("provider error envelope")
            page = payload["data"]
            rows, count, next_offset = page["games"], page["count"], page["next_offset"]
            if type(rows) is not list or type(count) is not int or count != len(rows):
                raise ValueError("invalid game page")
            if count > _PAGE_SIZE:
                raise ValueError("oversized game page")
            for row in rows:
                game_row = _normalize(row, league, start, end)
                if game_row["game"] in seen:
                    raise ValueError("duplicate game")
                seen.add(game_row["game"])
                games.append(game_row)
            if next_offset is None:
                return games
            if type(next_offset) is not int or not count or next_offset != params["offset"] + count:
                raise ValueError("invalid page offset")
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
            raise ValueError("invalid DunkAPI list_games payload") from None
        params["offset"] = next_offset
    raise RuntimeError("DunkAPI list_games exceeded six-request budget; narrow the dates")

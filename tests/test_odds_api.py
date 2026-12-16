import copy
from datetime import datetime, timedelta, timezone
import unittest
from unittest import mock
import urllib.error

import odds_api

# One real Odds API event (recorded 2026-12-11), trimmed to three books.
EVENT = {"commence_time": "2026-12-12T00:00:00Z", "home_team": "Maryland Terrapins", "away_team": "Michigan Wolverines",
         "bookmakers": [{"key": key, "last_update": "2026-12-11T12:00:00Z", "markets": [{"key": "spreads", "outcomes": [
             {"name": "Maryland Terrapins", "price": -110, "point": home},
             {"name": "Michigan Wolverines", "price": -110, "point": -home}]}]}
             for key, home in (("fanduel", 7.5), ("betrivers", 9.5), ("lowvig", 8.0))]}


NOW = datetime(2026, 12, 11, 13, 0, tzinfo=timezone.utc)


def margins(events, schedule):
    return {game: margin for game, (margin, _) in odds_api.home_margins(events, schedule, NOW).items()}


def espn_game(**fields):
    return {"game": "77", "tip": "2026-12-12T00:00:00Z", "home_full": "Maryland Terrapins",
            "away_full": "Michigan Wolverines", **fields}


class OddsApiTest(unittest.TestCase):
    def test_consensus_margin_is_home_minus_away_median(self):
        self.assertEqual(margins([EVENT], [espn_game()]), {"77": -8.0})  # Maryland +8 underdog

    def test_abbreviated_names_match_but_wrong_time_or_team_does_not(self):
        event = {**EVENT, "home_team": "Miss Valley St Delta Devilettes", "away_team": "South Carolina St Bulldogs"}
        game = espn_game(home_full="Mississippi Valley State Delta Devilettes", away_full="South Carolina State Bulldogs")
        self.assertEqual(margins([event], [game]), {})   # 'Miss Valley' vs 'Mississippi Valley': refuse to guess
        self.assertEqual(margins([EVENT], [espn_game(tip="2026-12-12T01:00:00Z")]), {})
        state = {**copy.deepcopy(EVENT), "home_team": "Maryland St Terrapins"}
        for book in state["bookmakers"]:
            book["markets"][0]["outcomes"][0]["name"] = "Maryland St Terrapins"
        self.assertEqual(margins([state], [espn_game(home_full="Maryland State Terrapins")]), {"77": -8.0})

    def test_a_book_that_has_not_updated_recently_is_left_out(self):
        event = copy.deepcopy(EVENT)
        event["bookmakers"][0]["last_update"] = "2026-12-05T00:00:00Z"          # fanduel's 7.5 is days old
        self.assertEqual(margins([event], [espn_game()]), {"77": -8.75})
        event["bookmakers"][1]["markets"][0]["last_update"] = "2026-12-05T00:00:00Z"    # the market's own time wins
        event["bookmakers"][2]["last_update"] = "2026-12-05T00:00:00Z"
        self.assertEqual(margins([event], [espn_game()]), {})
        del event["bookmakers"][2]["last_update"]                                # age unknown: unreadable
        self.assertEqual(odds_api.malformed([event], NOW), 1)

    def test_the_consensus_carries_its_oldest_update_and_refuses_future_ones(self):
        event = copy.deepcopy(EVENT)
        event["bookmakers"][1]["last_update"] = "2026-12-11T09:00:00Z"
        self.assertEqual(odds_api.home_margins([event], [espn_game()], NOW)["77"][1],
                         datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc))
        for book in event["bookmakers"]:
            book["last_update"] = "2026-12-12T00:02:00Z"      # after tip, eleven hours ahead of the clock
        self.assertEqual(margins([event], [espn_game()]), {})

    def test_the_same_tip_written_another_way_still_matches(self):
        self.assertEqual(margins([{**EVENT, "commence_time": "2026-12-12T00:00:00+00:00"}], [espn_game()]), {"77": -8.0})

    def test_poll_budget_fits_the_free_tier(self):
        now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
        stamp = lambda hours: (now - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")   # noqa: E731
        self.assertTrue(odds_api.may_poll([], now))
        self.assertFalse(odds_api.may_poll([stamp(1)], now))               # too soon
        self.assertTrue(odds_api.may_poll([stamp(2)], now))
        self.assertFalse(odds_api.may_poll([stamp(h / 2) for h in range(5, 29, 2)], now))  # daily cap of 12
        self.assertLessEqual(31 * odds_api.MAX_PER_DAY, 500)

    def test_fetch_reports_remaining_credits_and_never_puts_the_key_in_an_error(self):
        def refuse(url, timeout):
            raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
        with mock.patch("urllib.request.urlopen", refuse), self.assertRaises(RuntimeError) as raised:
            odds_api.fetch("sekrit", "W")
        self.assertEqual(str(raised.exception), "Odds API unavailable: HTTPError 401")

        def exhausted(url, timeout):
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {"x-requests-remaining": "0"}, None)
        with mock.patch("urllib.request.urlopen", exhausted), self.assertRaises(RuntimeError) as raised:
            odds_api.fetch("sekrit", "W")
        self.assertEqual(str(raised.exception), "Odds API unavailable: HTTPError 429, credits left 0")

        def reset(url, timeout):
            raise ConnectionResetError(url)
        with mock.patch("urllib.request.urlopen", reset), self.assertRaises(RuntimeError) as raised:
            odds_api.fetch("sekrit", "W")
        self.assertNotIn("sekrit", str(raised.exception))

        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b"[]"
        response.headers = {"x-requests-remaining": "495"}
        with mock.patch("urllib.request.urlopen", return_value=response):
            self.assertEqual(odds_api.fetch("sekrit", "W"), ([], "495"))


if __name__ == "__main__":
    unittest.main()

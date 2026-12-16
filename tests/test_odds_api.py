import copy
from datetime import datetime, timedelta, timezone
import unittest

import odds_api

# One real Odds API event (recorded 2026-12-11), trimmed to three books.
EVENT = {"commence_time": "2026-12-12T00:00:00Z", "home_team": "Maryland Terrapins", "away_team": "Michigan Wolverines",
         "bookmakers": [{"key": key, "markets": [{"key": "spreads", "outcomes": [
             {"name": "Maryland Terrapins", "price": -110, "point": home},
             {"name": "Michigan Wolverines", "price": -110, "point": -home}]}]}
             for key, home in (("fanduel", 7.5), ("betrivers", 9.5), ("lowvig", 8.0))]}


def espn_game(**fields):
    return {"game": "77", "tip": "2026-12-12T00:00:00Z", "home_full": "Maryland Terrapins",
            "away_full": "Michigan Wolverines", **fields}


class OddsApiTest(unittest.TestCase):
    def test_consensus_margin_is_home_minus_away_median(self):
        self.assertEqual(odds_api.home_margins([EVENT], [espn_game()]), {"77": -8.0})  # Maryland +8 underdog

    def test_abbreviated_names_match_but_wrong_time_or_team_does_not(self):
        event = {**EVENT, "home_team": "Miss Valley St Delta Devilettes", "away_team": "South Carolina St Bulldogs"}
        game = espn_game(home_full="Mississippi Valley State Delta Devilettes", away_full="South Carolina State Bulldogs")
        self.assertEqual(odds_api.home_margins([event], [game]), {})   # 'Miss Valley' vs 'Mississippi Valley': refuse to guess
        self.assertEqual(odds_api.home_margins([EVENT], [espn_game(tip="2026-12-12T01:00:00Z")]), {})
        state = {**copy.deepcopy(EVENT), "home_team": "Maryland St Terrapins"}
        for book in state["bookmakers"]:
            book["markets"][0]["outcomes"][0]["name"] = "Maryland St Terrapins"
        self.assertEqual(odds_api.home_margins([state], [espn_game(home_full="Maryland State Terrapins")]), {"77": -8.0})

    def test_poll_budget(self):
        now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
        stamp = lambda hours: (now - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")   # noqa: E731
        self.assertTrue(odds_api.may_poll([], now))
        self.assertFalse(odds_api.may_poll([stamp(1)], now))               # too soon
        self.assertTrue(odds_api.may_poll([stamp(2)], now))
        self.assertFalse(odds_api.may_poll([stamp(h) for h in (2, 4, 6, 8, 10, 12)], now))  # daily cap


if __name__ == "__main__":
    unittest.main()

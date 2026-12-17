"""Lock -> commit -> settle -> verify, through the real engine and a real git history.

ESPN is replaced by `fake_espn`, which serves hand-built normalized rows (labeled fixture).
The real-payload lifecycle is in test_live_recorded.py.
"""

import contextlib
from datetime import date, datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import live

TIP = datetime(2026, 12, 12, 0, 0, tzinfo=timezone.utc)   # 7 pm Eastern, Dec 11
GAME = {"game": "1", "league": "M", "home": 10, "away": 20, "home_name": "Home U", "away_name": "Away U",
        "tip": "2026-12-12T00:00:00Z", "neutral": False, "status": "scheduled", "status_code": "STATUS_SCHEDULED",
        "market_margin": 5.0, "market_open_margin": 4.0, "market_total": 140.0, "market_provider": "fixture"}


def history_rows():
    """Sixteen finals for each of teams 10 and 20 so neither is 'unrated'."""
    return [{"game": str(900 + i), "league": "M", "season": 2027, "day": date(2026, 11, 1 + i).toordinal(), "home": 10,
             "away": 20, "neutral": False, "home_score": 70, "away_score": 60, "tip": "2026-11-20T00:00:00Z"}
            for i in range(16)]


def forecast(league, history, targets):
    return [SimpleNamespace(margin=7.0, total=141.0, win_prob_home=0.75) for _ in targets]


FORECASTER = (forecast, lambda league: "fp", "test-model")


def fake_espn(state):
    """state['games'] maps league -> list of rows served for every date in range."""
    def fetch_range(league, start, end):
        return [dict(g) for g in state["games"].get(league, [])]
    return fetch_range


def git(directory, *args, when=None):
    env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when} if when else os.environ
    subprocess.run(("git", "-C", str(directory), *args), check=True, env=env, capture_output=True)


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        git(self.data, "init", "-q")
        git(self.data, "config", "user.email", "t@example.com")
        git(self.data, "config", "user.name", "t")
        (self.data / "games-M.csv").write_text("".join(
            f"{r['game']},{r['day']},{r['home']},{r['away']},0,{r['home_score']},{r['away_score']}\n"
            for r in history_rows()))
        (self.data / "games-W.csv").write_text("")
        self.state = {"games": {"M": [GAME], "W": [{**GAME, "league": "W", "game": "2"}]}}

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, when):
        git(self.data, "add", "-A")
        git(self.data, "commit", "-q", "-m", "x", when=when)

    def lock(self, now):
        return live.run_lock(self.data, "run-1", now=lambda: now, fetch_range=fake_espn(self.state),
                             forecaster=FORECASTER)

    def settle(self, now):
        return live.run_settle(self.data, "run-2", now=lambda: now, fetch_range=fake_espn(self.state),
                               model_id="test-model")

    def test_full_lifecycle_verified_and_scored_against_the_market(self):
        locked = TIP - timedelta(hours=3)
        report = self.lock(locked)
        self.assertEqual(report["M"]["new_locks"], 1)
        self.commit("2026-12-11T21:00:00Z")
        self.assertEqual(self.lock(locked + timedelta(minutes=30))["M"]["new_locks"], 0)  # idempotent

        # The market moves before tip, then the game ends 102-95 for the home side.
        self.state["games"]["M"] = [{**GAME, "market_margin": 6.5}]
        self.lock(locked + timedelta(hours=2))
        self.commit("2026-12-11T23:00:00Z")
        final = {**GAME, "status": "final", "status_code": "STATUS_FINAL", "home_score": 102, "away_score": 95}
        self.state["games"]["M"] = [final]
        self.assertEqual(self.settle(TIP + timedelta(hours=8))["M"]["settled"], 1)
        self.commit("2026-12-12T08:00:00Z")
        self.assertEqual(self.settle(TIP + timedelta(hours=9))["M"]["settled"], 0)  # idempotent

        site = json.loads((self.data / live.SITE).read_text())["leagues"]["M"]
        self.assertEqual(site["settled"], 1)
        self.assertEqual(site["mae"], 0.0)                    # forecast +7, actual +7
        self.assertEqual(site["versus_market"]["market_mae"], 0.5)   # closing line +6.5
        self.assertEqual(site["versus_market"]["ats"], {"win": 1, "loss": 0, "push": 0})
        self.assertEqual(site["versus_market"]["clv_mean"], 1.5)     # entry +5.0 -> close +6.5, model side home
        self.assertEqual(site["pending"], 0)

        # Signed errors (forecast minus actual) for the model, Elo and the closing line.
        rows = live.read_rows(self.data / live.LEDGER)
        lock = next(r for r in rows if r["kind"] == "lock" and r["league"] == "M")
        settled = next(r for r in rows if r["kind"] == "settlement" and r["league"] == "M")
        self.assertGreater(lock["elo_margin"], 0)               # the home side won all 16 earlier games
        self.assertEqual(settled["model"], "test-model")
        self.assertEqual(settled["model_signed_error"], 0.0)    # forecast +7, actual +7
        self.assertEqual(settled["market_signed_error"], -0.5)  # closing +6.5
        self.assertAlmostEqual(settled["elo_signed_error"], lock["elo_margin"] - 7, places=3)
        self.assertEqual(site["versus_elo"]["games"], 1)
        self.assertAlmostEqual(site["versus_elo"]["elo_mae"], abs(lock["elo_margin"] - 7), places=9)
        self.assertEqual((site["bias"]["model"], site["bias"]["market"]), (0.0, -0.5))

    def test_one_book_spelled_two_ways_counts_as_one_source(self):
        for spelling, hours, committed in (("Draft Kings", 3, "2026-12-11T21:30:00Z"),
                                           ("DraftKings", 2, "2026-12-11T22:30:00Z")):     # ESPN has used both
            self.state["games"]["M"] = [{**GAME, "game": "7" if " " in spelling else "1", "market_provider": spelling}]
            self.lock(TIP - timedelta(hours=hours, minutes=10))
            self.commit(committed)
        self.assertEqual({g["market_provider"] for g in json.loads(self.slate_json())["slate"] if g["league"] == "M"},
                         {"DraftKings"})
        self.state["games"]["M"] = [{**GAME, "game": game, "status": "final", "status_code": "STATUS_FINAL",
                                     "home_score": 102, "away_score": 95, "market_provider": spelling}
                                    for game, spelling in (("1", "DraftKings"), ("7", "Draft Kings"))]
        self.settle(TIP + timedelta(hours=8))
        self.commit("2026-12-12T08:00:00Z")
        live.write_site(self.data, TIP + timedelta(hours=9), "test-model")
        self.assertEqual(json.loads(self.slate_json())["leagues"]["M"]["versus_market"]["providers"], {"DraftKings": 2})

    def slate_json(self):
        return (self.data / live.SITE).read_text()

    def test_a_final_listed_the_other_way_round_is_read_in_the_lock_orientation(self):
        self.lock(TIP - timedelta(hours=3))
        self.commit("2026-12-11T21:00:00Z")
        self.state["games"]["M"] = [{**GAME, "home": 20, "away": 10, "status": "final", "status_code": "STATUS_FINAL",
                                     "home_score": 95, "away_score": 102, "market_margin": None}]
        self.settle(TIP + timedelta(hours=8))
        row = next(r for r in live.read_rows(self.data / live.LEDGER) if r["kind"] == "settlement")
        self.assertEqual((row["home_score"], row["away_score"], row["model_signed_error"]), (102, 95, 0.0))

    def test_a_final_between_different_teams_is_voided(self):
        self.lock(TIP - timedelta(hours=3))
        self.commit("2026-12-11T21:00:00Z")
        self.state["games"]["M"] = [{**GAME, "away": 30, "status": "final", "status_code": "STATUS_FINAL",
                                     "home_score": 70, "away_score": 60}]
        self.settle(TIP + timedelta(hours=8))
        self.assertEqual(live.read_rows(self.data / live.LEDGER)[-1]["reason"], "teams_changed")

    def test_a_line_committed_after_tip_does_not_count_and_clv_follows_the_entry_side(self):
        self.lock(TIP - timedelta(hours=3))                  # model +7, line +5
        self.commit("2026-12-11T21:00:00Z")
        self.state["games"]["M"] = [{**GAME, "market_margin": 9.0}]
        self.lock(TIP - timedelta(hours=2))                  # closes +9, past the forecast
        self.commit("2026-12-11T22:00:00Z")
        self.state["games"]["M"] = [{**GAME, "market_margin": 20.0}]
        self.lock(TIP - timedelta(seconds=12))
        self.commit("2026-12-12T00:00:03Z")                  # seen before tip, committed after
        self.state["games"]["M"] = [{**GAME, "status": "final", "status_code": "STATUS_FINAL",
                                     "home_score": 70, "away_score": 60}]
        self.settle(TIP + timedelta(hours=8))
        self.commit("2026-12-12T08:00:00Z")
        live.write_site(self.data, TIP + timedelta(hours=9), "test-model")
        versus = json.loads((self.data / live.SITE).read_text())["leagues"]["M"]["versus_market"]
        self.assertEqual((versus["market_mae"], versus["clv_mean"]), (1.0, 4.0))   # |9-10|; +5 -> +9 on the home side

    def test_a_ledger_without_git_history_counts_nothing(self):
        self.lock(TIP - timedelta(hours=3))
        self.commit("2026-12-11T21:00:00Z")
        self.state["games"]["M"] = [{**GAME, "status": "final", "status_code": "STATUS_FINAL",
                                     "home_score": 70, "away_score": 60}]
        self.settle(TIP + timedelta(hours=8))
        with tempfile.TemporaryDirectory() as bare:
            copy = Path(bare) / live.LEDGER
            copy.parent.mkdir(parents=True)
            copy.write_text((self.data / live.LEDGER).read_text())
            live.write_site(Path(bare), TIP + timedelta(hours=9), "test-model")
            site = json.loads((Path(bare) / live.SITE).read_text())
        self.assertEqual((site["leagues"]["M"]["settled"], site["unverified_pairs"], site["verification"]),
                         (0, 1, "unavailable"))

    def test_a_game_moved_earlier_does_not_count_a_later_forecast_or_line(self):
        self.lock(TIP - timedelta(hours=3))                              # 21:00 for a listed 00:00 tip
        self.commit("2026-12-11T21:00:00Z")
        self.state["games"]["M"] = [{**GAME, "market_margin": 9.0}]
        self.lock(TIP - timedelta(hours=1))
        self.commit("2026-12-11T23:00:00Z")
        moved = {**GAME, "status": "final", "status_code": "STATUS_FINAL", "home_score": 70, "away_score": 60,
                 "tip": "2026-12-11T22:00:00Z"}                          # it really tipped at 22:00
        self.state["games"]["M"] = [moved]
        self.settle(TIP + timedelta(hours=8))
        self.commit("2026-12-12T08:00:00Z")
        row = next(r for r in live.read_rows(self.data / live.LEDGER) if r["kind"] == "settlement")
        self.assertEqual(row["market_close"], 5.0)                      # the 23:00 line is after the real tip
        live.write_site(self.data, TIP + timedelta(hours=9), "test-model")
        versus = json.loads((self.data / live.SITE).read_text())["leagues"]["M"]["versus_market"]
        self.assertEqual((versus["market_mae"], versus["providers"]), (5.0, {"fixture": 1}))

    def test_a_game_that_tipped_before_the_forecast_was_committed_is_not_counted(self):
        self.lock(TIP - timedelta(hours=3))
        self.commit("2026-12-11T21:00:00Z")
        self.state["games"]["M"] = [{**GAME, "status": "final", "status_code": "STATUS_FINAL", "home_score": 70,
                                     "away_score": 60, "tip": "2026-12-11T20:00:00Z"}]
        self.settle(TIP + timedelta(hours=8))
        self.commit("2026-12-12T08:00:00Z")
        live.write_site(self.data, TIP + timedelta(hours=9), "test-model")
        site = json.loads((self.data / live.SITE).read_text())
        self.assertEqual((site["leagues"]["M"]["settled"], site["unverified_pairs"]), (0, 1))

    def test_the_slate_shows_only_forecasts_committed_before_tip(self):
        self.lock(TIP - timedelta(hours=3))
        self.commit("2026-12-12T00:01:00Z")                              # committed after the 00:00 tip
        live.write_site(self.data, TIP + timedelta(minutes=2), "test-model")
        site = json.loads((self.data / live.SITE).read_text())
        self.assertEqual((site["slate"], site["leagues"]["M"]["pending"], site["unverified_pairs"]), ([], 0, 1))

    def test_a_tip_moved_earlier_takes_the_game_and_its_late_line_off_the_slate(self):
        self.lock(TIP - timedelta(hours=3))
        self.commit("2026-12-11T21:00:00Z")
        self.state["games"]["M"] = [{**GAME, "market_margin": 9.0, "tip": "2026-12-11T22:00:00Z"}]
        self.lock(TIP - timedelta(hours=2, seconds=1))          # seen 21:59:59 ...
        self.commit("2026-12-11T22:00:03Z")                     # ... committed after the new tip
        live.write_site(self.data, TIP - timedelta(hours=1), "test-model")
        self.assertEqual(json.loads((self.data / live.SITE).read_text())["slate"], [])
        live.write_site(self.data, TIP - timedelta(hours=2, minutes=30), "test-model")
        shown = json.loads((self.data / live.SITE).read_text())["slate"][0]
        self.assertEqual(shown["market_margin"], 5.0)

    def test_an_empty_slate_fails_only_inside_the_regular_season(self):
        men_only = {"M": [GAME], "W": []}
        with self.assertRaises(live.EmptySlate):
            live.check_active_day(date(2027, 1, 15), men_only)
        for quiet in (date(2026, 11, 3), date(2026, 12, 23), date(2027, 3, 16), date(2027, 4, 7)):
            live.check_active_day(quiet, {"M": [], "W": []})

    def test_a_delayed_game_closes_on_the_last_line_before_its_new_tip(self):
        self.lock(TIP - timedelta(hours=3))                          # model +7, line +5, listed 00:00
        self.commit("2026-12-11T21:00:00Z")
        later = {**GAME, "tip": "2026-12-12T00:30:00Z"}
        self.state["games"]["M"] = [{**later, "market_margin": 6.5}]
        self.lock(TIP - timedelta(minutes=23))
        self.commit("2026-12-11T23:37:00Z")
        self.state["games"]["M"] = [{**later, "market_margin": 9.0}]
        self.lock(TIP + timedelta(minutes=7))
        self.commit("2026-12-12T00:07:00Z")                          # after 00:00, before the real tip
        self.state["games"]["M"] = [{**later, "status": "final", "status_code": "STATUS_FINAL",
                                     "home_score": 70, "away_score": 60}]
        self.settle(TIP + timedelta(hours=8))
        self.commit("2026-12-12T08:00:00Z")
        live.write_site(self.data, TIP + timedelta(hours=9), "test-model")
        versus = json.loads((self.data / live.SITE).read_text())["leagues"]["M"]["versus_market"]
        self.assertEqual((versus["market_mae"], versus["clv_mean"]), (1.0, 4.0))
        self.assertEqual(versus["ats"], {"win": 0, "loss": 1, "push": 0})     # model +7 < close +9 < actual +10

    def test_a_moved_game_without_a_line_leaves_the_slate_once_it_is_over(self):
        self.state["games"]["M"] = [{**GAME, "market_margin": None}]
        self.lock(TIP - timedelta(hours=3))
        self.commit("2026-12-11T21:00:00Z")
        self.state["games"]["M"] = [{**GAME, "market_margin": None, "tip": "2026-12-11T21:30:00Z", "status": "final",
                                     "status_code": "STATUS_FINAL", "home_score": 70, "away_score": 60}]
        self.lock(TIP - timedelta(minutes=23))                       # sees the final at 23:37
        self.commit("2026-12-11T23:37:00Z")
        live.write_site(self.data, TIP - timedelta(minutes=23), "test-model")
        self.assertEqual(json.loads((self.data / live.SITE).read_text())["slate"], [])

    def test_elo_baseline_ignores_the_target_day_and_orients_home_minus_away(self):
        played = [{**row, "season": 2027} for row in history_rows()]
        target = {"season": 2027, "day": played[-1]["day"] + 1, "home": 10, "away": 20, "neutral": True,
                  "home_score": 0, "away_score": 0}
        blowout = {**target, "home_score": 0, "away_score": 90}
        swapped = {**target, "home": 20, "away": 10}
        first = live.elo_home_margins("M", played + [target])[-1]
        self.assertEqual(live.elo_home_margins("M", played + [blowout])[-1], first)
        self.assertEqual(live.elo_home_margins("M", played + [swapped])[-1], -first)
        self.assertGreater(first, 0)

    def test_unverified_lock_is_excluded_from_the_record(self):
        self.lock(TIP - timedelta(hours=3))
        self.commit("2026-12-12T00:00:05Z")                   # committed after tip: cannot count as pre-tip
        self.state["games"]["M"] = [{**GAME, "status": "final", "status_code": "STATUS_FINAL",
                                     "home_score": 70, "away_score": 60}]
        self.settle(TIP + timedelta(hours=8))
        self.commit("2026-12-12T08:00:00Z")
        site = json.loads((self.data / live.SITE).read_text())
        self.assertEqual(site["leagues"]["M"]["settled"], 0)
        self.assertEqual(site["unverified_pairs"], 1)

    def test_legacy_fractional_timestamp_verifies_at_whole_second_commit_time(self):
        legacy = {"away": 20, "elo": 3.5, "game": "9", "home": 10, "home_edge": 2.0, "kind": "lock", "league": "M",
                  "recorded_at": "2026-12-11T07:10:01.749923Z", "run_id": "1", "scheduled_tip": "2026-12-12T01:00:00Z",
                  "source": "dunkapi_candidate"}
        path = self.data / live.LEDGER
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(legacy) + "\n")
        self.commit("2026-12-11T07:10:01Z")                   # the exact first-night timestamps
        self.assertTrue(live.verify(self.data)[("M", "9")]["lock"])

        settled = {"elo_error": 12.3, "game": "9", "home_edge_error": 13.4, "kind": "settlement", "league": "M",
                   "recorded_at": "2026-12-13T05:39:23.712478Z", "run_id": "2", "source": "dunkapi_candidate"}
        path.write_text(path.read_text() + json.dumps(settled) + "\n")
        self.commit("2026-12-13T05:39:23Z")                   # the old pipeline's settlement shape
        self.assertTrue(live.verify(self.data)[("M", "9")]["settlement"])
        live.write_site(self.data, datetime(2026, 12, 13, 6, tzinfo=timezone.utc), live.MODEL_ID)
        record = json.loads((self.data / live.SITE).read_text())["leagues"]["M"]
        self.assertEqual((record["settled"], record["pending"]), (0, 0))      # legacy never enters the headline

    def test_retired_model_lock_does_not_block_the_shipped_model(self):
        legacy = {"away": 20, "elo": 3.5, "game": "1", "home": 10, "home_edge": 2.0, "kind": "lock", "league": "M",
                  "recorded_at": "2026-12-11T05:39:23.712478Z", "run_id": "1",
                  "scheduled_tip": "2026-12-12T00:00:00Z", "source": "dunkapi_candidate"}
        path = self.data / live.LEDGER
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(legacy) + "\n")
        self.commit("2026-12-11T05:39:23Z")
        self.assertEqual(self.lock(TIP - timedelta(hours=3))["M"]["new_locks"], 1)
        self.commit("2026-12-11T21:00:00Z")
        self.assertEqual(self.lock(TIP - timedelta(hours=2))["M"]["new_locks"], 0)    # still idempotent
        self.state["games"]["M"] = [{**GAME, "status": "final", "status_code": "STATUS_FINAL",
                                     "home_score": 70, "away_score": 60}]
        self.settle(TIP + timedelta(hours=8))
        self.commit("2026-12-12T08:00:00Z")
        live.write_site(self.data, TIP + timedelta(hours=9), "test-model")
        record = json.loads((self.data / live.SITE).read_text())["leagues"]["M"]
        self.assertEqual((record["settled"], record["pending"], record["mae"]), (1, 0, 3.0))  # +7 vs +10

    def test_a_retired_model_settlement_is_labeled_and_never_reads_as_a_shipped_model_error(self):
        legacy = {"away": 20, "elo": 3.5, "game": "1", "home": 10, "home_edge": 2.0, "kind": "lock", "league": "M",
                  "recorded_at": "2026-12-11T05:39:23.712478Z", "run_id": "1",
                  "scheduled_tip": "2026-12-12T00:00:00Z", "source": "dunkapi_candidate"}
        path = self.data / live.LEDGER
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(legacy) + "\n")
        self.commit("2026-12-11T05:39:23Z")
        self.state["games"] = {"M": [{**GAME, "status": "final", "status_code": "STATUS_FINAL",
                                      "home_score": 70, "away_score": 60}], "W": []}
        self.settle(TIP + timedelta(hours=8))
        row = json.loads(path.read_text().splitlines()[-1])
        self.assertEqual((row["kind"], row["model"]), ("settlement", live.LEGACY_MODEL))
        self.assertIsNone(row["model_signed_error"])
        self.assertEqual(row["elo_signed_error"], -6.5)         # old Elo +3.5, actual +10

    def women(self, **game):
        """A women's slate as ESPN serves it (no line), ten hours before tip."""
        row = {**GAME, "league": "W", "game": "2", "home_full": "Home U Owls", "away_full": "Away U Hawks", **game}
        for field in ("market_margin", "market_open_margin", "market_total", "market_provider"):
            row.pop(field)
        self.state["games"] = {"M": [{k: v for k, v in GAME.items() if not k.startswith("market_")}], "W": [row]}
        (self.data / "games-W.csv").write_text((self.data / "games-M.csv").read_text())    # both teams rated
        (self.data / "games-W.csv").open("a").write("".join(
            f"{950 + i},{date(2026, 11, 1 + i).toordinal()},10,50,0,70,60\n" for i in range(16)))

    def lock_with_odds(self, odds_fetch, key="k"):
        report = live.run_lock(self.data, "run-1", now=lambda: TIP - timedelta(hours=10),
                               fetch_range=fake_espn(self.state), forecaster=FORECASTER, odds_key=key,
                               odds_fetch=odds_fetch)
        rows = [json.loads(line) for line in (self.data / live.LEDGER).read_text().splitlines()]
        return report, {r["league"]: r for r in rows if r["kind"] == "lock"}

    def event(self, home="Home U Owls", away="Away U Hawks"):
        return {"commence_time": GAME["tip"], "home_team": home, "away_team": away, "bookmakers": [
            {"last_update": "2026-12-11T04:00:00Z",
             "markets": [{"outcomes": [{"name": home, "point": -3.5}]}]}]}

    def test_a_womens_line_is_captured_when_the_forecast_is_locked_hours_before_tip(self):
        self.women()
        calls = []
        report, locks = self.lock_with_odds(lambda key, league: (calls.append(league) or [self.event()], "495"))
        self.assertEqual(calls, ["W"])                              # one call, women only
        self.assertEqual((locks["W"]["market_margin"], locks["W"]["market_status"]), (3.5, None))
        self.assertEqual(report["W"]["odds_api"], {"result": "ok", "events": 1, "matched": 1, "credits_left": "495"})
        self.assertEqual(locks["M"]["market_status"], "no_line")    # ESPN lists none and men are not polled

    def test_a_lock_without_a_line_records_why(self):
        def broken(key, league):
            raise RuntimeError("Odds API unavailable: HTTPError 401")
        cases = [("no_line", lambda key, league: ([], "495"), "k"),
                 ("unmatched", lambda key, league: ([self.event(away="Hawks of Elsewhere")], "495"), "k"),
                 ("api_error", broken, "k"),
                 ("not_polled", broken, None)]
        for status, odds_fetch, key in cases:
            with self.subTest(status):
                self.tearDown()
                self.setUp()
                self.women()
                _, locks = self.lock_with_odds(odds_fetch, key)
                self.assertEqual((locks["W"]["market_margin"], locks["W"]["market_status"]), (None, status))
                self.commit("2026-12-11T14:00:00Z")
                live.write_site(self.data, TIP - timedelta(hours=9), "test-model")
                slate = json.loads((self.data / live.SITE).read_text())["slate"]
                self.assertEqual({g["league"]: g["market_status"] for g in slate}["W"], status)

    def test_a_line_read_between_lock_runs_is_kept_for_the_next_forecast(self):
        self.women()
        early = {**self.state["games"]["W"][0], "game": "3", "home": 30, "away": 40, "home_full": "Early U Elks",
                 "away_full": "Dawn U Doves", "tip": "2026-12-11T18:00:00Z"}     # keeps the first run polling
        self.state["games"]["W"].append(early)
        calls = []
        def odds(key, league):
            calls.append(league)
            return [self.event(), {**self.event("Early U Elks", "Dawn U Doves"), "commence_time": early["tip"]}], "495"
        for hours, run in ((19, "run-1"), (17.5, "run-2")):    # game 2 enters the window inside the poll gap
            live.run_lock(self.data, run, now=lambda: TIP - timedelta(hours=hours), fetch_range=fake_espn(self.state),
                          forecaster=FORECASTER, odds_key="k", odds_fetch=odds)
        rows = [json.loads(line) for line in (self.data / live.LEDGER).read_text().splitlines()]
        lock, line = [r for r in rows if r["game"] == "2"]
        self.assertEqual(calls, ["W"])
        self.assertEqual((lock["market_margin"], lock["market_status"]), (3.5, None))
        first_poll = live.iso(TIP - timedelta(hours=19))
        self.assertEqual((lock["market_seen_at"], line["seen_at"]), (first_poll, first_poll))    # when it was read
        self.state["games"]["W"] = [{**early, "game": "4", "tip": "2026-12-11T23:00:00Z"},
                                    {**self.state["games"]["W"][0], "game": "5"}]
        live.run_lock(self.data, "run-3", now=lambda: TIP - timedelta(hours=14), fetch_range=fake_espn(self.state),
                      forecaster=FORECASTER, odds_key=None, odds_fetch=odds)    # hours later: nothing stale is reused
        rows = [json.loads(line) for line in (self.data / live.LEDGER).read_text().splitlines()]
        self.assertEqual([r["market_margin"] for r in rows if r["game"] == "5"], [None])

    def test_a_kept_line_does_not_follow_the_game_to_another_opponent(self):
        self.women()
        early = {**self.state["games"]["W"][0], "game": "3", "home": 30, "away": 40, "home_full": "Early U Elks",
                 "away_full": "Dawn U Doves", "tip": "2026-12-11T18:00:00Z"}
        self.state["games"]["W"].append(early)
        for hours, away, name in ((19, 20, "Away U Hawks"), (17.5, 50, "Other U Rams")):    # visitor replaced
            self.state["games"]["W"][0].update(away=away, away_full=name)
            live.run_lock(self.data, "run", now=lambda: TIP - timedelta(hours=hours), fetch_range=fake_espn(self.state),
                          forecaster=FORECASTER, odds_key="k", odds_fetch=lambda k, w: ([self.event()], "495"))
        rows = [json.loads(line) for line in (self.data / live.LEDGER).read_text().splitlines()]
        self.assertEqual([r["market_margin"] for r in rows if r["game"] == "2"], [None])

    def test_a_poll_log_in_the_old_list_shape_is_still_read(self):
        self.women()
        (self.data / "oddsapi-polls.json").write_text('["2026-12-11T01:00:00Z"]\n')
        _, locks = self.lock_with_odds(lambda key, league: ([self.event()], "495"))
        self.assertEqual(locks["W"]["market_margin"], 3.5)

    def test_a_kept_line_expires_with_the_books_own_update_time(self):
        self.women()
        early = {**self.state["games"]["W"][0], "game": "3", "home": 30, "away": 40, "home_full": "Early U Elks",
                 "away_full": "Dawn U Doves", "tip": "2026-12-11T18:00:00Z"}
        self.state["games"]["W"].append(early)
        event = self.event()
        event["bookmakers"][0]["last_update"] = "2026-12-10T17:30:00Z"      # 11.5 h old at the first run, 13 h at the second
        for hours in (19, 17.5):
            live.run_lock(self.data, "run", now=lambda: TIP - timedelta(hours=hours), fetch_range=fake_espn(self.state),
                          forecaster=FORECASTER, odds_key="k", odds_fetch=lambda k, w: ([event], "495"))
        rows = [json.loads(line) for line in (self.data / live.LEDGER).read_text().splitlines()]
        self.assertEqual([r["market_margin"] for r in rows if r["game"] == "2"], [None])

    def test_a_kept_line_drops_only_the_books_that_have_expired(self):
        self.women()
        early = {**self.state["games"]["W"][0], "game": "3", "home": 30, "away": 40, "home_full": "Early U Elks",
                 "away_full": "Dawn U Doves", "tip": "2026-12-11T18:00:00Z"}
        self.state["games"]["W"].append(early)
        event = self.event()
        book = event["bookmakers"][0]
        event["bookmakers"] = [     # 11.5 h old at the first run and 13 h at the second, written with an offset
            {**book, "last_update": "2026-12-10T22:30:00+05:00",
             "markets": [{"outcomes": [{"name": "Home U Owls", "point": -9.5}]}]},
            book, book]
        for hours in (19, 17.5):
            live.run_lock(self.data, "run", now=lambda: TIP - timedelta(hours=hours), fetch_range=fake_espn(self.state),
                          forecaster=FORECASTER, odds_key="k", odds_fetch=lambda k, w: ([event], "495"))
        rows = [json.loads(line) for line in (self.data / live.LEDGER).read_text().splitlines()]
        self.assertEqual([r["market_margin"] for r in rows if r["game"] == "2" and r["kind"] == "lock"], [3.5])
        kept = json.loads((self.data / "oddsapi-polls.json").read_text())["quotes"]
        self.assertNotIn("key", json.dumps(kept))                  # spreads and times only, no bookmaker names
        self.assertEqual(kept[0]["bookmakers"][0]["last_update"], "2026-12-10T17:30:00Z")

    def test_a_listed_game_without_a_spread_is_no_line_not_a_failed_match(self):
        self.women()
        _, locks = self.lock_with_odds(lambda key, league: ([{**self.event(), "bookmakers": []}], "495"))
        self.assertEqual(locks["W"]["market_status"], "no_line")

    def test_a_malformed_odds_payload_costs_no_forecast(self):
        null_point = self.event()
        null_point["bookmakers"][0]["markets"][0]["outcomes"][0]["point"] = None
        for name, bad in (("empty", {}), ("bad time", {**self.event(), "commence_time": "bad"}),
                          ("null point", null_point), ("not an object", "x")):
            with self.subTest(name):
                self.tearDown()
                self.setUp()
                self.women()
                report, locks = self.lock_with_odds(lambda key, league: ([bad], "495"))
                self.assertEqual(sorted(locks), ["M", "W"])
                self.assertEqual(locks["W"]["market_status"], "api_error")
                self.assertEqual(report["W"]["odds_api"]["malformed_events"], 1)

    def test_ledger_edits_after_the_commit_are_refused(self):
        self.lock(TIP - timedelta(hours=3))
        self.commit("2026-12-11T21:00:00Z")
        path = self.data / live.LEDGER
        path.write_text(path.read_text().replace('"margin": 7.0', '"margin": -10.0'))
        with self.assertRaisesRegex(ValueError, "differs from the committed rows"):
            live.write_site(self.data, TIP, "test-model")

    def test_postponed_and_stale_locks_are_voided_not_left_pending(self):
        self.lock(TIP - timedelta(hours=3))
        self.commit("2026-12-11T21:00:00Z")
        self.state["games"]["M"] = [{**GAME, "status": "void", "status_code": "STATUS_POSTPONED"}]
        self.settle(TIP + timedelta(hours=8))
        rows = live.read_rows(self.data / live.LEDGER)
        self.assertEqual([r["kind"] for r in rows], ["lock", "line", "void"])
        self.assertEqual(rows[2]["reason"], "postponed")

        stale = {**GAME, "game": "3", "tip": "2026-12-12T01:00:00Z"}
        self.state["games"]["M"] = [stale]
        self.lock(TIP - timedelta(hours=2))
        self.state["games"]["M"] = []                         # the game vanishes from ESPN
        with self.assertRaises(live.EmptySlate):
            self.settle(TIP + timedelta(days=6))
        self.assertEqual(live.read_rows(self.data / live.LEDGER)[-1]["reason"], "unresolved_after_5_days")

    def test_window_lead_and_unrated_rules(self):
        now = TIP - timedelta(hours=3)
        far = {**GAME, "game": "4", "tip": "2026-12-12T22:00:00Z"}      # > 18 h away
        soon = {**GAME, "game": "5", "tip": iso(now + timedelta(minutes=5))}
        unknown = {**GAME, "game": "6", "home": 777}
        tbd = {**GAME, "game": "7", "tip_known": False}
        self.state["games"]["M"] = [GAME, far, soon, unknown, tbd]
        report = self.lock(now)["M"]
        self.assertEqual((report["new_locks"], report["skipped"]),
                         (1, {"unrated": 1, "too_late": 1, "time_tbd": 1}))

    def test_empty_slate_on_an_active_day_is_a_failure(self):
        self.state["games"]["M"] = []
        with self.assertRaises(live.EmptySlate):
            self.lock(TIP - timedelta(hours=3))
        for failure, code in ((live.EmptySlate("x"), 2), (RuntimeError("ESPN down"), 1)):   # CLI: never green
            with patch.object(live, "run_lock", side_effect=failure), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(live.main(["lock", "--data", str(self.data)]), code)
        live.check_active_day(date(2026, 12, 25), {"M": [], "W": []})        # Christmas is quiet


def iso(moment):
    return live.iso(moment)


if __name__ == "__main__":
    unittest.main()

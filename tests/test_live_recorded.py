"""A real game, end to end: recorded ESPN pre-tip scoreboard -> lock -> commit -> recorded final -> settle.

tests/fixtures/espn_recorded.json holds trimmed, unmodified ESPN scoreboard events for real games,
captured once before tip and once after the finals (capture times are in the file). Only the forecast is
a fixed stand-in; every other input, the spreads, the finals and the commit timestamps, is real or
produced by the shipped code. Expected numbers are recomputed here straight from the raw events.
"""

from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

import espn
import live

RECORDED = json.loads((Path(__file__).parent / "fixtures" / "espn_recorded.json").read_text())
CAPTURED = datetime.fromisoformat(RECORDED["pretip_captured_at"].replace("Z", "+00:00"))
SETTLED = datetime.fromisoformat(RECORDED["final_captured_at"].replace("Z", "+00:00"))


def games(events):
    return [espn._normalize(event, "M") for event in events]


def git(directory, *args, when=None):
    env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when} if when else os.environ
    subprocess.run(("git", "-C", str(directory), *args), check=True, env=env, capture_output=True)


class RecordedGameTest(unittest.TestCase):
    def test_the_book_is_named_once_whatever_ESPN_calls_it(self):
        import copy
        event = next(e for e in RECORDED["pretip"] if e["competitions"][0].get("odds"))
        for sent, expected in (("Draft Kings", "DraftKings"), ("DraftKings", "DraftKings"), ("FanDuel", "FanDuel"),
                               (None, "unknown")):
            changed = copy.deepcopy(event)
            changed["competitions"][0]["odds"][0]["provider"]["name"] = sent
            row = espn._normalize(changed, "M")
            self.assertEqual((row["market_provider"], "market_margin" in row), (expected, True), sent)

    def test_real_games_settle_with_verified_commit_times_and_market_comparison(self):
        pre, final = games(RECORDED["pretip"]), games(RECORDED["final"])
        self.assertTrue(all(g["status"] == "scheduled" for g in pre))
        self.assertTrue(all(g["status"] == "final" for g in final))
        self.assertTrue(all(CAPTURED < espn.parse_tip(g["tip"]) for g in pre))
        served = {"M": pre, "W": [espn._normalize(e, "W") for e in RECORDED["women_listed"]]}

        def forecast(league, history, targets):     # fixed stand-in: home by 7
            return [SimpleNamespace(margin=7.0, total=140.0, win_prob_home=0.75) for _ in targets]

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            git(data, "init", "-q")
            git(data, "config", "user.email", "t@example.com")
            git(data, "config", "user.name", "t")
            (data / "games-W.csv").write_text("")
            # Give every team in the slate 16 earlier games so none is skipped as unrated.
            teams = sorted({g[k] for g in pre for k in ("home", "away")})
            rows = [f"{900000 + n * 100 + i},{date(2026, 11, 1).toordinal() + i},{team},{teams[(n + 1) % len(teams)]},0,70,60"
                    for n, team in enumerate(teams) for i in range(16)]
            (data / "games-M.csv").write_text("\n".join(rows) + "\n")

            def fetch(league, start, end):
                return [dict(g) for g in served.get(league, [])]

            lock_time = CAPTURED.replace(microsecond=0)
            report = live.run_lock(data, "recorded-1", now=lambda: lock_time, fetch_range=fetch,
                                   forecaster=(forecast, lambda league: "fp", "recorded-model"),
                                   odds_key=None)
            locked = report["M"]["new_locks"]
            self.assertEqual(locked, len(pre))
            git(data, "add", "-A")
            git(data, "commit", "-q", "-m", "lock", when=(lock_time + timedelta(seconds=20)).strftime("%Y-%m-%dT%H:%M:%SZ"))

            served["M"] = final
            settle_time = SETTLED.replace(microsecond=0)
            live.run_settle(data, "recorded-2", now=lambda: settle_time, fetch_range=fetch, model_id="recorded-model")
            git(data, "add", "-A")
            git(data, "commit", "-q", "-m", "settle", when=(settle_time + timedelta(seconds=20)).strftime("%Y-%m-%dT%H:%M:%SZ"))

            live.write_site(data, settle_time + timedelta(seconds=30), "recorded-model")   # after the commit, as in the workflow
            proof = live.verify(data)
            self.assertTrue(all(v["lock"] and v["settlement"] for v in proof.values()))
            site = json.loads((data / live.SITE).read_text())
            line = site["leagues"]["M"]

        # Expected values straight from the raw recorded events.
        expected_model, expected_market = [], []
        for before, after in zip(pre, final):
            actual = after["home_score"] - after["away_score"]
            expected_model.append(abs(7.0 - actual))
            if "market_margin" in before:
                expected_market.append(abs(before["market_margin"] - actual))
        self.assertEqual(site["unverified_pairs"], 0)
        self.assertEqual(line["settled"], len(pre))
        self.assertAlmostEqual(line["mae"], sum(expected_model) / len(expected_model), places=9)
        versus = line["versus_market"]
        self.assertEqual(versus["games"], len(expected_market))
        self.assertGreater(versus["games"], 0, "the recording must include real market lines")
        self.assertAlmostEqual(versus["market_mae"], sum(expected_market) / len(expected_market), places=9)
        self.assertEqual(line["pending"], 0)
        signed = [7.0 - (after["home_score"] - after["away_score"]) for after in final]
        self.assertAlmostEqual(line["bias"]["model"], sum(signed) / len(signed), places=9)
        self.assertEqual(line["versus_elo"]["games"], len(pre))


if __name__ == "__main__":
    unittest.main()

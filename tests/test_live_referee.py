"""Offline contract checks. These inputs do not count as live games."""
from datetime import datetime, timezone
from unittest import TestCase

from live_nightly import forecasts, model_game
from live_referee import evaluate, timestamp


class LiveRefereeTest(TestCase):
    def test_one_late_pair_does_not_hide_other_league(self):
        locked = "2026-12-09T15:00:00Z"
        published = "2026-12-09T16:00:00Z"
        settled = "2026-12-10T15:00:00Z"
        end = "2026-12-10T16:00:00Z"
        witnesses = {
            "a": {"event": "schedule", "run_id": "1", "published_at": published},
            "b": {"event": "schedule", "run_id": "2", "published_at": end},
        }
        identity = {"game": "1", "home": 11, "away": 42}
        locks = [("a", timestamp(locked), dict(
            identity, kind="lock", league=league, run_id="1", recorded_at=locked,
            scheduled_tip="2026-12-09T20:00:00Z", elo=7, home_edge=2,
        )) for league in ("M", "W")]
        settlements = [("b", timestamp(settled), dict(
            identity, kind="settlement", league=league, run_id="2",
            recorded_at=settled, elo_error=3, home_edge_error=8,
        )) for league in ("M", "W")]
        finals = [dict(identity, league=league, actual_tip=tip, home_score=80,
                       away_score=70, completed_at="2026-12-09T23:00:00Z")
                  for league, tip in (("M", published), ("W", "2026-12-09T20:01:00Z"))]
        report = evaluate(locks + settlements, witnesses, finals)
        self.assertEqual(report["M"]["status_counts"], {"late_actual_tip": 1})
        self.assertEqual(report["W"]["paired_n"], 1)
        self.assertEqual(report["W"]["elo_mae"], "3")
        self.assertEqual(report["W"]["home_edge_mae"], "8")
        report = evaluate(locks + settlements, witnesses, finals[:1])
        self.assertEqual(report["W"]["status_counts"], {"missing_independent_final": 1})

    def test_target_margins_follow_matchup_order_and_exclude_target_scores(self):
        observed = datetime(2026, 12, 9, 15, tzinfo=timezone.utc)
        today = observed.date()
        history = model_game({"home": 42, "away": 11, "neutral": False},
                             today.replace(day=8), 82, 72)
        targets = [{"game": "4", "league": "M", "home": 42, "away": 11, "neutral": False,
                    "scheduled_tip": "2026-12-09T20:00:00Z"},
                   {"game": "5", "league": "M", "home": 1, "away": 2, "neutral": True,
                    "scheduled_tip": "2026-12-09T22:00:00Z"}]
        pairs = [(row, model_game(row, today, 0, 0)) for row in targets]
        rows = forecasts("M", [history], pairs, observed, "1")
        self.assertEqual([(row["game"], row["elo"], row["home_edge"]) for row in rows],
                         [("4", 12, 10), ("5", 0, 0)])

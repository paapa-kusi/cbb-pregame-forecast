import sqlite3
import unittest
from datetime import datetime

from forecasts import issue, open_forecasts, paired, settle
from observations import observe


def tick(value):
    return datetime.fromisoformat("2026-12-06T"+value+"+00:00")


class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.db = open_forecasts(":memory:")
        self.addCleanup(self.db.close)

    def row(self, at="16:00:00", state="scheduled", tip="18:00:00", game="x", source="acc"):
        observe(self.db, game=game, source=source, observed_at="2026-12-06T"+at+"Z",
                tipoff="2026-12-06T"+tip+"Z" if tip else None, status=state,
                url=f"https://{source}.example/result",
                home_points=80 if state == "final" else None, away_points=75 if state == "final" else None)

    def issue(self, when="17:00:00", game="x"):
        return issue(self.db, game, 4.0, 2.0, "test-v1", clock=lambda: tick(when))

    def settle(self, when="21:00:00", game="x"):
        return settle(self.db, game, clock=lambda: tick(when))

    def test_frozen_pair_and_exact_tip_boundary(self):
        self.row()
        with self.assertRaises(ValueError):
            self.issue("18:00:00")
        first = self.issue()
        self.assertEqual(first["frozen_tipoff"], "2026-12-06T18:00:00Z")
        with self.assertRaisesRegex(ValueError, "already issued"):
            self.issue("17:02:00")
        self.row("20:03:00", "final")
        scored = self.settle()
        self.assertEqual(scored["status"], "scored")
        self.assertEqual(scored["actual_margin"], 5)
        evidence = paired(self.db, clock=lambda: tick("22:00:00"))
        self.assertEqual(evidence["scored"], 1)
        self.assertEqual(evidence["mae"], {"candidate": 1.0, "home_edge": 3.0})
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE forecast SET home_edge=2")

    def test_report_only_includes_outcomes_settled_strictly_before_cutoff(self):
        self.row()
        self.issue()
        self.row(game="pending")
        self.issue(game="pending")
        self.row("20:03:00", "final")
        self.settle("21:00:00")

        for cutoff, scored in (("20:59:59", 0), ("21:00:00", 0), ("21:00:01", 1)):
            with self.subTest(cutoff=cutoff):
                report = paired(self.db, clock=lambda: tick(cutoff))
                expected = {
                    "issued": 2, "scored": scored, "void": 0, "requires_review": 0,
                    "unresolved": 2 - scored,
                    "mae": {"candidate": 1.0, "home_edge": 3.0} if scored else None,
                }
                self.assertEqual(report, {
                    "mode": "prospective_frozen_paired_margin", **expected,
                    "by_model_id": {"test-v1": expected},
                })

    def test_reset_to_original_tip_does_not_erase_postponement(self):
        self.row()
        self.issue()
        self.row("17:15:00", "postponed", None)
        self.row("17:30:00", "scheduled")
        self.row("20:03:00", "final")
        self.assertEqual(self.settle()["status"], "void_schedule_changed")
        self.assertEqual(paired(self.db, clock=lambda: tick("22:00:00"))["scored"], 0)

    def test_final_required_and_conflicting_finals_stay_pending(self):
        self.row()
        self.issue()
        self.assertEqual(self.settle()["status"], "pending_final")
        self.row("20:03:00", "final")
        observe(self.db, game="x", source="team", observed_at="2026-12-06T20:04:00Z",
                tipoff="2026-12-06T18:00:00Z", status="final", home_points=81, away_points=75,
                url="https://team.example/result")
        self.assertEqual(self.settle()["status"], "pending_conflict")
        self.assertEqual(paired(self.db, clock=lambda: tick("22:00:00"))["unresolved"], 1)

    def test_no_evidence_at_issuance_second_or_from_future(self):
        self.row(at="17:00:00")
        with self.assertRaises(ValueError):
            self.issue()
        self.row(at="17:01:00")
        with self.assertRaisesRegex(ValueError, "future"):
            self.issue()

    def test_late_correction_quarantines_report_not_immutable_receipt(self):
        self.row()
        self.issue()
        self.row("20:03:00", "final")
        self.assertEqual(self.settle()["status"], "scored")
        observe(self.db, game="x", source="acc", observed_at="2026-12-06T21:07:00Z",
                tipoff="2026-12-06T18:00:00Z", status="final", home_points=81, away_points=75,
                url="https://acc.example/result")
        boundary = paired(self.db, clock=lambda: tick("21:07:00"))
        self.assertEqual((boundary["scored"], boundary["requires_review"]), (1, 0))
        self.assertEqual(boundary["mae"], {"candidate": 1.0, "home_edge": 3.0})
        report = paired(self.db, clock=lambda: tick("22:00:00"))
        self.assertEqual((report["scored"], report["requires_review"]), (0, 1))
        self.assertEqual(self.settle("22:00:00")["actual_margin"], 5)

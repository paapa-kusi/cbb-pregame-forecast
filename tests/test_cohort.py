"""Synthetic, local-only prospective protocol regressions; not live evidence."""
import copy
import io
import json
from contextlib import closing, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from cohort import capture, declare, demo_spec, lock, open_cohort, report, settle


BASE = datetime(2030, 1, 1, tzinfo=timezone.utc)


def clock(days=0, hours=0, seconds=0):
    return lambda: BASE + timedelta(days=days, hours=hours, seconds=seconds)


class CohortTests(unittest.TestCase):
    def setUp(self):
        self.db = open_cohort(":memory:")
        self.addCleanup(self.db.close)
        self.spec = demo_spec(BASE)
        declare(self.db, self.spec, mode="fixture", clock=clock())

    def row(self, game="syn-00", status="scheduled", **changes):
        match = next(g for g in self.spec["games"] if g["game"] == game)
        row = {**match, "source": "synthetic", "status": status}
        if status == "final":
            row.update(home_points=80, away_points=75)
        row.update(changes)
        return row

    def history(self):
        rows = []
        for team, margin in (("syn-home", 10), ("syn-away", 2)):
            for index in range(5):
                rows.append({"game": f"{team}-prior-{index}", "home": team,
                             "away": f"syn-opponent-{index}", "division": "NCAA-D1", "neutral": False,
                             "tipoff": (BASE - timedelta(days=6-index)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                             "source": "synthetic", "status": "final", "home_points": 70+margin,
                             "away_points": 70})
        return rows

    def ready(self):
        capture(self.db, self.history() + [self.row()], clock=clock(hours=1))
        return lock(self.db, "syn-00", clock=clock(hours=2))

    def test_predeclaration_size_span_duplicates_and_past(self):
        variants = []
        small = copy.deepcopy(self.spec)
        small["games"].pop()
        variants.append(small)
        short = copy.deepcopy(self.spec)
        for game in short["games"]:
            game["tipoff"] = "2030-01-02T18:00:00Z"
        variants.append(short)
        duplicate = copy.deepcopy(self.spec)
        duplicate["games"][-1] = duplicate["games"][0]
        variants.append(duplicate)
        past = copy.deepcopy(self.spec)
        past["games"][0]["tipoff"] = "2030-01-01T00:00:00Z"
        variants.append(past)
        for spec in variants:
            with self.subTest(spec=spec["games"][-1]), closing(open_cohort(":memory:")) as db:
                with self.assertRaises(ValueError):
                    declare(db, spec, mode="fixture", clock=clock())
                self.assertEqual(db.execute("SELECT count(*) FROM cohort_protocol").fetchone()[0], 0)

    def test_frozen_computed_pair_and_traceable_error(self):
        frozen = self.ready()
        self.assertEqual((frozen["candidate"], frozen["home_edge"]), (6, 2))
        self.assertEqual(len(frozen["feature_receipts"]), 10)
        with self.assertRaises(ValueError):
            lock(self.db, "syn-00", clock=clock(hours=3))
        capture(self.db, [self.row(status="final")], clock=clock(days=2))
        first = settle(self.db, "syn-00", clock=clock(days=2, seconds=1))
        self.assertEqual(first["actual_margin"], 5)
        result = report(self.db, clock=clock(days=2, seconds=2))
        self.assertEqual(result["counts"], {"scored": 1, "not_locked": 49})
        self.assertEqual(result["paired"]["mae"], {"candidate": 1, "home_edge": 3})
        self.assertEqual(result["paired"]["mean_error_difference"], -2)
        self.assertEqual(result["coverage"]["scored_fraction"], 1/50)
        self.assertEqual(result["live_verdict"], "not_prospective_evidence")
        self.assertEqual(result["games"][0]["candidate_absolute_error"], 1)
        self.assertEqual(result["reliability"]["candidate"][1]["mean_actual"], 5)
        self.assertEqual(len(result["receipts"]), 12)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE cohort_lock SET document='{}'")

    def test_adversarial_post_tip_backdate_and_exact_boundaries(self):
        capture(self.db, self.history() + [self.row()], clock=clock(hours=1))
        at_receipt = lock(self.db, "syn-00", clock=clock(hours=1))
        self.assertEqual(at_receipt["reason"], "missing_schedule")
        # A failed attempt is permanently explicit, never replaced by a better result.
        self.assertEqual(report(self.db, clock=clock(hours=2))["counts"], {"skipped": 1, "not_locked": 49})
        backdated = self.history()[0]
        backdated["recorded_at"] = "2029-12-01T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "fields"):
            capture(self.db, [backdated], clock=clock(days=2))
        with self.assertRaisesRegex(ValueError, "clock"):
            capture(self.db, self.history(), clock=clock())
        capture(self.db, [self.row(game="syn-01")], clock=clock(hours=2))
        at_tip = lock(self.db, "syn-01", clock=lambda: datetime.fromisoformat(self.spec["games"][1]["tipoff"].replace("Z", "+00:00")))
        self.assertEqual(at_tip["reason"], "at_or_after_tip")

    def test_after_tip_injection_cannot_change_frozen_features(self):
        original = self.ready()
        malicious = self.history()[0]
        malicious["home_points"] = 999
        capture(self.db, [malicious], clock=clock(days=2))
        result = report(self.db, clock=clock(days=2, seconds=1))
        self.assertEqual(result["games"][0]["lock"], original)
        self.assertEqual(result["games"][0]["lock"]["candidate"], 6)

    def test_missing_and_ambiguous_evidence_are_denominator_cases(self):
        capture(self.db, [self.row()], clock=clock(hours=1))
        missing = lock(self.db, "syn-00", clock=clock(hours=2))
        self.assertEqual(missing["reason"], "missing_history")
        result = report(self.db, clock=clock(days=20))
        self.assertEqual(result["counts"], {"skipped": 1, "missed_lock": 49})
        self.assertIsNone(result["paired"])
        self.assertEqual(result["skip_reasons"], {"missing_history": 1})

    def test_postponement_reset_and_score_correction_quarantine(self):
        self.ready()
        capture(self.db, [self.row(status="postponed", tipoff=None)], clock=clock(hours=3))
        capture(self.db, [self.row()], clock=clock(hours=4))
        self.assertEqual(settle(self.db, "syn-00", clock=clock(hours=5))["status"], "void_schedule_changed")
        # A different game is locked and scored, then corrected with the same margin.
        capture(self.db, [self.row(game="syn-01")], clock=clock(hours=6))
        lock(self.db, "syn-01", clock=clock(hours=7))
        capture(self.db, [self.row(game="syn-01", status="final")], clock=clock(days=3))
        first = settle(self.db, "syn-01", clock=clock(days=3, seconds=1))
        capture(self.db, [self.row(game="syn-01", status="final", home_points=81, away_points=76)], clock=clock(days=3, seconds=2))
        before = report(self.db, clock=clock(days=3, seconds=2))
        self.assertEqual(before["counts"]["scored"], 1)
        after = report(self.db, clock=clock(days=3, seconds=3))
        self.assertEqual(after["counts"]["requires_review"], 1)
        self.assertNotIn("scored", after["counts"])
        self.assertEqual(after["counts"]["void_schedule_changed"], 1)
        self.assertEqual(settle(self.db, "syn-01", clock=clock(days=4)), first)

    def test_conflicting_finals_remain_unsettled(self):
        self.ready()
        capture(self.db, [self.row(status="final")], clock=clock(days=2))
        capture(self.db, [self.row(status="final", home_points=81)], clock=clock(days=2, seconds=1))
        result = settle(self.db, "syn-00", clock=clock(days=2, seconds=2))
        self.assertEqual(result["status"], "pending_conflict")
        self.assertEqual(report(self.db, clock=clock(days=2, seconds=3))["counts"]["pending_conflict"], 1)

    def test_capture_batch_is_atomic_and_source_allowlisted(self):
        with self.assertRaises(ValueError):
            capture(self.db, [self.row(), self.row(source="unapproved")], clock=clock(hours=1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM cohort_receipt").fetchone()[0], 0)
        with self.assertRaises(ValueError):
            capture(self.db, [self.row(home="wrong-team")], clock=clock(hours=1))

    def test_cli_demo_persists_fixture_and_report_reproduces(self):
        import app
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as directory:
            db = str(Path(directory) / "fixture.sqlite")
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(app.main(["cohort-demo", "--db", db]), 0)
            demo = json.loads(output.getvalue())
            self.assertEqual(demo["cohort_size"], 50)
            self.assertGreaterEqual(demo["cohort_span_days"], 14)
            self.assertEqual(demo["counts"], {"scored": 47, "requires_review": 1, "void_schedule_changed": 1, "skipped": 1})
            self.assertEqual(demo["live_verdict"], "not_prospective_evidence")
            again = io.StringIO()
            with redirect_stdout(again), patch("cohort._utc_now", return_value=BASE + timedelta(days=30)):
                self.assertEqual(app.main(["cohort-report", "--db", db]), 0)
            self.assertEqual(json.loads(again.getvalue()), demo)

    def test_live_declaration_rejects_synthetic_sources(self):
        with closing(open_cohort(":memory:")) as db:
            with self.assertRaisesRegex(ValueError, "synthetic"):
                declare(db, self.spec, clock=clock())

    def test_existing_legacy_database_is_not_migrated(self):
        from forecasts import open_forecasts
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as directory:
            path = Path(directory) / "legacy.sqlite"
            with closing(open_forecasts(path)) as db:
                before = list(db.execute("SELECT name FROM sqlite_master ORDER BY name"))
            with self.assertRaisesRegex(ValueError, "separate"):
                open_cohort(path)
            with closing(open_forecasts(path, read_only=True)) as db:
                self.assertEqual([tuple(r) for r in db.execute("SELECT name FROM sqlite_master ORDER BY name")], [tuple(r) for r in before])

    def test_baseline_derivation_and_training_leak_rejected(self):
        for change in ("wrong_mean", "future_final", "neutral"):
            spec = copy.deepcopy(self.spec)
            if change == "wrong_mean":
                spec["home_edge"] = 3
            elif change == "neutral":
                spec["baseline_evidence"]["games"][0]["neutral"] = True
            else:
                spec["baseline_evidence"]["games"][0]["tipoff"] = "2030-01-02T00:00:00Z"
            with self.subTest(change=change), closing(open_cohort(":memory:")) as db:
                with self.assertRaises(ValueError):
                    declare(db, spec, mode="fixture", clock=clock())

    def test_ambiguous_history_is_not_replaced_with_older_games(self):
        spec = copy.deepcopy(self.spec)
        spec["sources"]["other"] = {"url": "https://other.example/result", "authorization": "Synthetic"}
        with closing(open_cohort(":memory:")) as db:
            declare(db, spec, mode="fixture", clock=clock())
            capture(db, self.history() + [self.row()], clock=clock(hours=1))
            disputed = self.history()[0]
            disputed.update(source="other", home_points=81)
            capture(db, [disputed], clock=clock(hours=2))
            result = lock(db, "syn-00", clock=clock(hours=3))
            self.assertEqual(result["reason"], "ambiguous_history")

    def test_paired_day_cluster_error_and_settlement_cutoff(self):
        self.ready()
        capture(self.db, [self.row(game="syn-01")], clock=clock(hours=3))
        lock(self.db, "syn-01", clock=clock(hours=4))
        capture(self.db, [self.row(status="final"), self.row(game="syn-01", status="final", home_points=76)], clock=clock(days=4))
        settle(self.db, "syn-00", clock=clock(days=4, seconds=1))
        settle(self.db, "syn-01", clock=clock(days=4, seconds=2))
        boundary = report(self.db, clock=clock(days=4, seconds=2))
        self.assertEqual(boundary["counts"]["scored"], 1)
        self.assertEqual(boundary["counts"]["awaiting_settlement"], 1)
        paired = report(self.db, clock=clock(days=4, seconds=3))["paired"]
        self.assertEqual(paired["mae"], {"candidate": 3, "home_edge": 2})
        self.assertEqual(paired["mean_error_difference"], 1)
        self.assertEqual(paired["day_cluster_standard_error"], 3)
        self.assertAlmostEqual(paired["approximate_95_percent_interval"][0], -4.88)
        self.assertEqual((paired["candidate_better"], paired["home_edge_better"]), (1, 1))

    def test_stale_schedule_and_neutral_baseline(self):
        capture(self.db, self.history() + [self.row(game="syn-49")], clock=clock(hours=1))
        self.assertEqual(lock(self.db, "syn-49", clock=clock(days=4))["reason"], "stale_schedule")
        spec = copy.deepcopy(self.spec)
        spec["games"][0]["neutral"] = True
        with closing(open_cohort(":memory:")) as db:
            declare(db, spec, mode="fixture", clock=clock())
            capture(db, self.history() + [self.row(neutral=True)], clock=clock(hours=1))
            frozen = lock(db, "syn-00", clock=clock(hours=2))
            self.assertEqual((frozen["candidate"], frozen["home_edge"]), (4, 0))

    def test_model_hash_change_rejects_new_locks(self):
        capture(self.db, self.history() + [self.row()], clock=clock(hours=1))
        with patch("cohort.MODEL", "changed"):
            # The executable bytes, not a mutable caller-supplied version label, are pinned.
            with patch("cohort.Path.read_bytes", return_value=b"different executable"):
                with self.assertRaisesRegex(ValueError, "engine changed"):
                    lock(self.db, "syn-00", clock=clock(hours=2))

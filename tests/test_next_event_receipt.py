import json
import sqlite3
import subprocess
import sys
import unittest

from next_event_receipt import ReplayLedger, adjudicate, fixture, replay, snapshot


LOCK = "2026-12-06T18:00:00Z"
TIP = "2026-12-06T19:00:00Z"
AFTER = "2026-12-06T22:00:00Z"


class NextEventReceiptTest(unittest.TestCase):
    def setUp(self):
        self.event, self.inputs, self.finals = fixture()
        self.ledger = ReplayLedger()
        self.addCleanup(self.ledger.conn.close)

    def lock(self, when=LOCK):
        self.ledger.ingest(self.inputs)
        return self.ledger.lock(self.event, when)["document"]

    def settle(self, finals, when=AFTER):
        self.ledger.ingest(finals)
        return self.ledger.settle(self.event["game"], when)["document"]

    def test_exact_boundaries(self):
        schedule = self.inputs[-1]
        schedule["available_at"] = LOCK
        self.assertEqual(self.lock()["reason"], "missing_schedule")

    def test_one_second_before_schedule_and_exact_scheduled_tip(self):
        self.inputs[-1]["available_at"] = "2026-12-06T17:59:59Z"
        self.assertEqual(self.lock(TIP)["reason"], "at_or_after_scheduled_tip")

    def test_lock_freezes_selected_inputs_and_both_model_configs(self):
        self.inputs[-1]["available_at"] = "2026-12-06T17:59:59Z"
        receipt = self.lock()
        self.assertEqual(receipt["mode"], "synthetic_fixture_replay")
        self.assertEqual(receipt["status"], "locked")
        self.assertEqual(len(receipt["inputs"]["history"]), 10)
        self.assertEqual(receipt["models"]["rolling"]["step"], 0.10)
        self.assertEqual(receipt["models"]["incumbent"]["window"], 5)
        self.assertEqual(receipt["teams"][self.event["home"]]["eligible_games"], 5)
        self.assertEqual(receipt["teams"][self.event["away"]]["last_five_mean"], -4)
        self.assertEqual(len(receipt["inputs"]["history"][0]["sha256"]), 64)
        self.assertAlmostEqual(receipt["predictions"]["incumbent"], 7)
        self.assertAlmostEqual(receipt["predictions"]["rolling"], 4.70624)
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.conn.execute("DELETE FROM replay_receipt")
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.conn.execute("UPDATE replay_receipt SET sha256 = 'tampered'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.conn.execute("INSERT OR REPLACE INTO replay_receipt SELECT * FROM replay_receipt")

    def test_same_utc_day_and_equal_availability_excluded_for_both(self):
        for change in ({"available_at": LOCK}, {
            "scheduled_tip_utc": "2026-12-06T12:00:00Z",
            "completed_at": "2026-12-06T14:00:00Z",
            "available_at": "2026-12-06T15:00:00Z",
        }):
            with self.subTest(change=change), ReplayLedger() as ledger:
                inputs = [self.inputs[0] | change, *self.inputs[1:]]
                ledger.ingest(inputs)
                receipt = ledger.lock(self.event, LOCK)["document"]
                self.assertEqual(receipt["reason"], "sparse_history")
                self.assertEqual(receipt["teams"][self.event["home"]]["eligible_games"], 4)
                self.assertIsNone(receipt["predictions"])

    def test_withhold_pair_for_sparse_history_and_keep_decision(self):
        self.inputs.pop(0)
        self.assertEqual(self.lock()["reason"], "sparse_history")
        self.assertEqual(self.settle(self.finals)["status"], "withheld")
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.lock(self.event, LOCK)

    def test_matching_fixture_finals_score_the_same_actual_margin(self):
        self.lock()
        settlement = self.settle(self.finals)
        self.assertEqual(settlement["status"], "scored_fixture")
        self.assertEqual(len(settlement["official_finals"]), 2)
        self.assertIsNone(settlement["actual_tip_utc"])
        self.assertEqual(settlement["actual_margin"], 5)
        self.assertAlmostEqual(settlement["absolute_errors"]["incumbent"], 2)
        self.assertAlmostEqual(settlement["absolute_errors"]["rolling"], 0.29376)

    def test_settlement_fails_closed(self):
        first, second = self.finals
        later_schedule = self.inputs[-1] | {"version": "late-schedule",
                                           "available_at": "2026-12-06T21:30:00Z"}
        cases = (
            ([first, second, later_schedule], "final_status_revised"),
            ([second | {"issuer": "fixture-aggregator", "url": "https://aggregator.example/final"}],
             "insufficient_official_issuers"),
            ([first], "insufficient_official_issuers"),
            ([first, second | {"issuer": first["issuer"], "url": first["url"], "version": "v2"}],
             "insufficient_official_issuers"),
            ([first, second | {"url": first["url"]}], "insufficient_official_issuers"),
            ([first, second | {"issuer": "fixture-aggregator",
                              "url": "https://aggregator.example/final"}], "insufficient_official_issuers"),
            ([first, second | {"home_points": 80}], "conflicting_finals"),
            ([first, second | {"neutral": False}], "event_changed"),
            ([first, second | {"home": first["away"], "away": first["home"]}], "event_changed"),
            ([first, second | {"scheduled_tip_utc": "2026-12-06T19:30:00Z"}], "event_changed"),
            ([first, second | {"available_at": TIP}], "early_final"),
            ([first, second | {"available_at": AFTER}], "insufficient_official_issuers"),
            ([first | {"actual_tip_utc": LOCK}, second], "actual_tip_at_or_before_lock"),
            ([first | {"actual_tip_utc": "2026-12-06T17:59:59Z"}, second],
             "actual_tip_at_or_before_lock"),
        )
        for finals, reason in cases:
            with self.subTest(reason=reason, finals=finals), ReplayLedger() as ledger:
                ledger.ingest(self.inputs)
                ledger.lock(self.event, LOCK)
                ledger.ingest(finals)
                result = ledger.settle(self.event["game"], AFTER)["document"]
                self.assertEqual((result["status"], result["reason"]), ("pending", reason))
                self.assertNotIn("absolute_errors", result)

    def test_competing_vetoes_preserve_reason_and_evidence_order(self):
        lock = self.lock()
        history, schedule = self.inputs[0], self.inputs[-1]
        backdated = history | {"version": "backdated", "available_at": "2026-12-06T17:50:00Z"}
        late = history | {"version": "late", "available_at": LOCK}
        first, second = [row | {"actual_tip_utc": LOCK} for row in self.finals]
        resumed = schedule | {"version": "resumed", "available_at": AFTER}
        cancelled = resumed | {"version": "cancelled", "status": "cancelled"}
        rows = [*self.inputs, late, backdated, second, first]

        expected = {
            "official_finals": [snapshot(second), snapshot(first)],
            "event_versions": [snapshot(schedule), snapshot(second), snapshot(first)],
            "actual_tip_utc": LOCK,
            "snapshot_revisions": [snapshot(backdated), snapshot(late)],
            "snapshot_removed": [snapshot(history)],
            "status": "pending",
            "reason": "snapshot_revised",
        }
        self.assertEqual(list(adjudicate(lock, rows).items()), list(expected.items()))
        del expected["snapshot_revisions"], expected["snapshot_removed"]
        expected["reason"] = "actual_tip_at_or_before_lock"
        self.assertEqual(adjudicate(lock, [*self.inputs, second, first]), expected)

        expected.update(official_finals=[snapshot(second)], actual_tip_utc=None)
        expected["event_versions"].append(snapshot(resumed))
        expected["reason"] = "final_status_revised"
        self.assertEqual(adjudicate(lock, [*rows, resumed]), expected)
        expected["event_versions"].append(snapshot(cancelled))
        expected["reason"] = "event_changed"
        self.assertEqual(adjudicate(lock, [*rows, resumed, cancelled]), expected)

    def test_changed_version_id_reuse_rejects_entire_ingest(self):
        self.lock()
        first, second = self.finals
        with self.assertRaisesRegex(ValueError, "version ID reused"):
            self.ledger.ingest([first, second, first | {"home_points": 81}])
        self.assertEqual(self.settle([])["reason"], "insufficient_official_issuers")

    def test_rolling_rating_batches_shared_opponent_by_utc_day(self):
        for row in self.inputs[:-1]:
            row["away"] = "synthetic-shared-opponent"
        predictions = self.lock()["predictions"]
        self.assertAlmostEqual(predictions["incumbent"], 7)
        # The shared opponent cancels in each day's home-away rating difference.
        self.assertAlmostEqual(predictions["rolling"], 14 * (1 - 0.9 ** 5))

    def test_later_revision_quarantines_without_mutating_lock_or_settlement(self):
        self.lock()
        original = self.settle(self.finals, "2026-12-06T21:45:00Z")
        revision = self.inputs[0] | {
            "version": "revision", "home_points": 88, "available_at": "2026-12-06T21:50:00Z",
        }
        result = self.settle([revision])
        self.assertEqual(result["reason"], "snapshot_revised")
        self.assertEqual(self.ledger.read("settlement", self.event["game"], original["adjudicated_at"])
                         ["document"], original)

    def test_known_post_lock_actual_and_later_final_conflict(self):
        self.lock()
        actual = "2026-12-06T19:02:00Z"
        finals = [row | {"actual_tip_utc": actual} for row in self.finals]
        self.assertEqual(self.settle(finals, "2026-12-06T21:45:00Z")["actual_tip_utc"], actual)
        correction = finals[0] | {
            "version": "correction", "home_points": 81, "available_at": "2026-12-06T21:50:00Z",
        }
        self.assertEqual(self.settle([correction])["reason"], "conflicting_finals")

    def test_matching_score_corrections_do_not_create_second_eligible_score(self):
        self.lock()
        original = self.settle(self.finals, "2026-12-06T21:45:00Z")
        self.assertEqual(original["actual_margin"], 5)
        revisions = [row | {"version": "corrected", "home_points": 81,
                            "available_at": "2026-12-06T21:50:00Z"} for row in self.finals]
        later = self.settle(revisions)
        self.assertEqual((later["status"], later["reason"]), ("pending", "conflicting_finals"))
        self.assertNotIn("absolute_errors", later)
        self.assertEqual(self.ledger.read("settlement", self.event["game"], original["adjudicated_at"])
                         ["document"], original)

    def test_convergence_before_first_assessment_preserves_disagreement(self):
        self.lock()
        first, second = self.finals
        revised = second | {"version": "corrected", "available_at": "2026-12-06T21:50:00Z"}
        result = self.settle([first, second | {"home_points": 81}, revised])
        self.assertEqual((result["status"], result["reason"]), ("pending", "conflicting_finals"))
        self.assertNotIn("absolute_errors", result)

    def test_unchanged_second_adjudication_does_not_emit_another_score(self):
        self.lock()
        first = self.settle(self.finals, "2026-12-06T21:45:00Z")
        self.assertEqual(first["status"], "scored_fixture")
        later = self.settle([])
        self.assertEqual(later["status"], "already_scored")
        self.assertNotIn("absolute_errors", later)

    def test_backdated_history_revision_identifies_both_versions(self):
        lock = self.lock()
        original = lock["inputs"]["history"][0]
        revision = original["version"] | {
            "version": "backdated", "home_points": 88,
            "available_at": "2026-12-06T17:50:00Z",
        }
        result = self.settle([revision, *self.finals])
        self.assertEqual(result["reason"], "snapshot_revised")
        self.assertEqual(result["snapshot_revisions"][0]["version"], revision)
        self.assertEqual(len(result["snapshot_revisions"][0]["sha256"]), 64)
        self.assertEqual(result["snapshot_removed"], [original])

    def test_single_issuer_actual_is_unconfirmed_but_early_reports_still_veto(self):
        self.lock()
        first, second = self.finals
        actual = "2026-12-06T18:30:00Z"
        self.assertEqual(self.settle([first | {"actual_tip_utc": actual}, second],
                                     "2026-12-06T21:45:00Z")["actual_tip_utc"], None)
        early = first | {"version": "early", "actual_tip_utc": LOCK,
                         "available_at": "2026-12-06T21:50:00Z"}
        reverted = first | {"version": "reverted", "available_at": "2026-12-06T21:55:00Z"}
        result = self.settle([early, reverted])
        self.assertEqual(result["reason"], "actual_tip_at_or_before_lock")
        self.assertIn(early, [ref["version"] for ref in result["event_versions"]])

    def test_two_matching_earlier_than_scheduled_actual_reports(self):
        self.lock()
        actual = "2026-12-06T18:30:00Z"
        result = self.settle([row | {"actual_tip_utc": actual,
                                     "completed_at": "2026-12-06T18:55:00Z"}
                              for row in self.finals])
        self.assertEqual((result["status"], result["actual_tip_utc"]), ("scored_fixture", actual))
        self.assertEqual(result["event"]["scheduled_tip_utc"], TIP)

    def test_schedule_changed_and_reverted_after_lock_stays_pending(self):
        self.lock()
        original = self.inputs[-1]
        changed = original | {"version": "changed", "available_at": "2026-12-06T18:10:00Z",
                              "scheduled_tip_utc": "2026-12-06T19:30:00Z"}
        reverted = original | {"version": "reverted", "available_at": "2026-12-06T18:20:00Z"}
        self.assertEqual(self.settle([changed, reverted, *self.finals])["reason"], "event_changed")

    def test_bad_receipt_digest_prevents_scoring(self):
        self.lock()
        self.ledger.conn.execute("DROP TRIGGER replay_receipt_no_update")
        self.ledger.conn.execute("UPDATE replay_receipt SET sha256 = 'tampered'")
        self.ledger.ingest(self.finals)
        with self.assertRaisesRegex(ValueError, "receipt digest mismatch"):
            self.ledger.settle(self.event["game"], AFTER)

    def test_cli_replay_is_deterministic_and_permanently_labeled(self):
        first = subprocess.check_output([sys.executable, "-B", "next_event_receipt.py", "--replay"])
        second = subprocess.check_output([sys.executable, "-B", "next_event_receipt.py", "--replay"])
        self.assertEqual(first, second)
        self.assertEqual(json.loads(first), replay())
        self.assertEqual(replay()["mode"], "synthetic_fixture_replay")
        self.assertEqual(replay()["withheld"]["document"]["reason"], "sparse_history")


if __name__ == "__main__":
    unittest.main()

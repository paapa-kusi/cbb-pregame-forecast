"""Synthetic acceptance cases for the separate prospective ledger."""

from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import prospective_receipt as live


def fixture():
    captured = "2026-12-06T07:00:00Z"
    games = {}
    for index in range(5):
        for team, points in (("a", 80), ("b", 66)):
            game = f"{team}{index}"
            games[game] = [dict(game=game, home=team, away="opponent", neutral=True,
                                scheduled_tip_utc=f"2026-12-0{index + 1}T12:00:00Z",
                                status="final", home_points=points, away_points=70)]
    event = dict(game="g", home="a", away="b", neutral=False,
                 scheduled_tip_utc="2026-12-06T20:00:00Z", home_name="Synthetic A",
                 away_name="Synthetic B", status="scheduled")
    games["g"] = [event]
    games["later"] = [event | dict(game="later", scheduled_tip_utc="2026-12-23T20:00:00Z")]
    return live.Capture(captured, "a" * 64, games, 12), event


class ProspectiveReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "fixture.sqlite"
        self.capture, self.event = fixture()
        self.now = datetime(2026, 12, 6, 8, tzinfo=timezone.utc)

    def test_active_plan_rejects_a_changed_reference_recipe_for_new_cohort(self):
        changed = live.implementation() | {"recipe_sha256": "f" * 64}
        with patch.object(live, "implementation", return_value=changed):
            with self.assertRaisesRegex(ValueError, "unapproved.*recipe"):
                live.register(self.path, self.capture, clock=lambda: self.now)
        self.assertFalse(self.path.exists())

        config_sha = live.model_digest(changed)
        protocol = live.declare(self.capture, self.now - timedelta(seconds=1), config_sha)
        with self.assertRaisesRegex(ValueError, "unapproved.*recipe"):
            live.prepare(self.capture, self.now, protocol, live.digest(live.canonical(protocol)),
                         {}, {}, changed)

    def test_dry_run_and_retry_keep_one_exact_receipt(self):
        dry = live.record(self.path, self.capture, persist=False, clock=lambda: self.now)
        self.assertFalse(self.path.exists())
        self.assertEqual(dry["assessments"], {"eligible": 1, "outside_lock_window": 1})
        live.register(self.path, self.capture, clock=lambda: self.now - timedelta(seconds=1))
        first = live.record(self.path, self.capture, persist=True, clock=lambda: self.now)
        second = live.readback(self.path)
        self.assertEqual(first, second)
        self.assertEqual(first["counts"]["locked"], 1)
        self.assertEqual(first["counts"]["pending"], 1)
        self.assertEqual(first["example"]["predictions"]["incumbent"], 16.374464)
        conn = live.connect(self.path, read_only=True)
        try:
            stored, _ = live.documents(conn, "frozen_lock")["g"]
        finally:
            conn.close()
        self.assertEqual(stored["execution_plan_sha256"], live.APPROVED_FAST_PLAN_SHA256)
        self.assertEqual(stored["implementation_sha256"], live.implementation()["implementation_sha256"])
        self.assertNotEqual(stored["execution_plan_sha256"], stored["recipe_sha256"])
        retry = live.record(self.path, self.capture, persist=True,
                            clock=lambda: self.now + timedelta(days=4))
        self.assertEqual(first, retry)

    def test_prepare_reuses_history_without_changing_canonical_evidence(self):
        games = self.capture.games
        for index in range(6):
            event = self.event | {"game": f"extra{index}", "neutral": index % 2 == 0,
                                  "scheduled_tip_utc": f"2026-12-06T{10 + index}:00:00Z"}
            games[event["game"]] = [event]
        games["extra1"].append(games["extra1"][0] | {"status": "postponed"})
        games["extra2"][0] |= {"home": "sparse"}
        games["extra3"][0] |= {"scheduled_tip_utc": self.now.strftime(live.UTC)}
        games["duplicate-final"] = [games["a0"][0] | {"game": "duplicate-final"}]
        games["a5"] = [games["a0"][0] | {"game": "a5", "scheduled_tip_utc": "2026-12-01T13:00:00Z"}]
        games["a6"] = [games["a0"][0] | {"game": "a6", "scheduled_tip_utc": "2026-12-05T13:00:00Z",
                                         "neutral": False, "home_points": 88}]
        config_sha = live.model_digest(live.implementation())
        self.assertEqual(config_sha, "c9e80d54112659ac70d2e1bf2cdb1535fa9aa8a319c11133fbbcf118d849bd91")
        protocol = live.declare(self.capture, self.now - timedelta(seconds=1), config_sha)
        protocol["members"].extend([self.event | {"game": "missing"}, games["extra3"][0]])
        games["extra0"][0] = games["extra0"][0] | {"neutral": False}
        args = (self.capture, self.now, protocol, live.digest(live.canonical(protocol)), {}, {}, {})
        with patch.object(live, "features", wraps=live.features) as legacy_features:
            result = live.prepare(*args)
        self.assertEqual(legacy_features.call_count, 0)
        assessments, additions, history, history_sha = result
        self.assertEqual(history_sha, live.digest(live.canonical(history)))
        self.assertNotIn("duplicate-final", {row["game"] for row in history})
        self.assertEqual(assessments["extra0"], "contradictory_event")
        self.assertEqual(assessments["extra2"], "sparse_history")
        self.assertEqual(assessments["extra3"], "at_or_after_tip")
        self.assertEqual(assessments["missing"], "missing_schedule")
        self.assertTrue({"g", "extra4", "extra5"} <= additions.keys())
        doubleheader = additions["g"]["feature_evidence"]["teams"]["a"]["last_five"][-2:]
        self.assertEqual([game["game"] for game in doubleheader], ["a4", "a6"])
        for event in protocol["members"]:
            game = event["game"]
            reason, feature = live.evaluate(event, self.capture, self.now, history)
            self.assertEqual(assessments[game], reason)
            if feature:
                self.assertEqual(live.canonical(additions[game]["feature_evidence"]), live.canonical(feature))

        # At the same cutoff, a new snapshot must use its own scores and rating state.
        games["a6"][0] = games["a6"][0] | {"home_points": 99}
        changed = live.prepare(*args)[1]["g"]["feature_evidence"]
        self.assertNotEqual(changed, additions["g"]["feature_evidence"])

    def test_unapproved_wrapped_evaluator_cannot_write_under_frozen_config(self):
        live.register(self.path, self.capture, clock=lambda: self.now - timedelta(seconds=1))
        original = live.evaluate_snapshot

        @wraps(original)
        def changed(*args):
            reason, evidence = original(*args)
            if evidence:
                evidence["predictions"]["rolling"] += 5
            return reason, evidence

        with patch.object(live, "evaluate_snapshot", changed), self.assertRaisesRegex(ValueError, "fast plan"):
            live.record(self.path, self.capture, persist=True, clock=lambda: self.now)
        self.assertEqual(live.readback(self.path)["counts"]["locked"], 0)

    def test_unapproved_snapshot_methods_cannot_write_under_frozen_config(self):
        live.register(self.path, self.capture, clock=lambda: self.now - timedelta(seconds=1))

        for method in ("__init__", "team"):
            original = getattr(live.SnapshotFeatures, method)

            @wraps(original)
            def changed(*args):
                return original(*args)

            with self.subTest(method=method), patch.object(live.SnapshotFeatures, method, changed):
                with self.assertRaisesRegex(ValueError, "fast plan"):
                    live.record(self.path, self.capture, persist=True, clock=lambda: self.now)
        self.assertEqual(live.readback(self.path)["counts"]["locked"], 0)

    def test_unsupported_plan_source_or_dependency_fails_closed(self):
        live.register(self.path, self.capture, clock=lambda: self.now - timedelta(seconds=1))
        getsource = live.inspect.getsource

        def missing_source(item):
            if item is live.evaluate_snapshot.__code__:
                raise OSError("source unavailable")
            return getsource(item)

        for change in (patch.object(live, "STEP", 0.2),
                       patch.object(live.inspect, "getsource", missing_source)):
            live.plan_source_sha256.cache_clear()
            with change, self.assertRaisesRegex(ValueError, "fast plan"):
                live.record(self.path, self.capture, persist=True, clock=lambda: self.now)
        self.assertEqual(live.readback(self.path)["counts"]["locked"], 0)

    def test_prepare_skips_feature_replay_when_all_events_fail_precheck(self):
        protocol = live.declare(self.capture, self.now - timedelta(seconds=1),
                                live.model_digest(live.implementation()))
        protocol["members"].extend(self.event | {"game": game} for game in ("missing", "conflicting"))
        self.capture.games["conflicting"] = [
            self.event | {"game": "conflicting", "status": "postponed"},
        ]
        calls = []
        constructor = live.SnapshotFeatures.__init__.__code__

        def count_replays(frame, event, arg):
            if event == "call" and frame.f_code is constructor:
                calls.append(event)

        previous = sys.getprofile()
        try:
            sys.setprofile(count_replays)
            assessments, additions, history, _ = live.prepare(
                self.capture, self.now, protocol, live.digest(live.canonical(protocol)), {"g": None}, {}, {})
        finally:
            sys.setprofile(previous)
        self.assertEqual(assessments, {"g": "already_locked", "later": "outside_lock_window",
                                       "missing": "missing_schedule", "conflicting": "contradictory_event"})
        self.assertFalse(additions)
        self.assertEqual(len(history), 10)
        self.assertEqual(calls, [])

    def test_expiry_exactly_at_cutoff_and_same_instant_fail(self):
        for now in (live.stamp(self.capture.observed_at),
                    live.stamp(self.capture.observed_at) + timedelta(hours=72)):
            with self.subTest(now=now), self.assertRaisesRegex(ValueError, "fresh"):
                live.register(self.path, self.capture, clock=lambda: now)

    def test_readback_before_first_lock_keeps_declared_denominator(self):
        from prospective_finals import OfficialCapture

        live.register(self.path, self.capture, clock=lambda: self.now)
        summary = live.readback(self.path)
        self.assertEqual(summary["counts"], {"declared": 2, "locked": 0, "pending": 0, "scored": 0})
        self.assertEqual(summary["assessments"], {"not_assessed": 2})
        self.assertIsNone(summary["last_lock_batch_at"])
        self.assertNotIn("paired_mae", summary)
        with self.assertRaisesRegex(ValueError, "first lock"):
            live.settle(self.path, OfficialCapture(self.capture.observed_at, "b" * 64, {}, []),
                        clock=lambda: self.now)

    def test_readback_rejects_settlement_without_linked_official_evidence(self):
        live.register(self.path, self.capture, clock=lambda: self.now - timedelta(seconds=1))
        batch = live.record(self.path, self.capture, persist=True, clock=lambda: self.now)
        conn = live.connect(self.path, read_only=False)
        try:
            live.insert(conn, "settlement", "g", {
                "status": "scored", "lock_sha256": batch["example"]["receipt_sha256"],
                "official_batch_sha256": "b" * 64, "official_evidence_sha256": "c" * 64,
                "scored_at": "2026-12-06T23:00:00Z", "actual_margin": 10,
                "absolute_errors": {"incumbent": 0, "rolling": 0},
            })
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(ValueError, "settlement evidence"):
            live.readback(self.path)

    def test_tip_boundary_and_disagreeing_state(self):
        reason, _ = live.evaluate(self.event, self.capture, live.stamp(self.event["scheduled_tip_utc"]))
        self.assertEqual(reason, "at_or_after_tip")
        self.capture.games["g"].append(self.event | {"status": "postponed"})
        reason, _ = live.evaluate(self.event, self.capture, self.now)
        self.assertEqual(reason, "contradictory_event")

    def test_current_utc_day_finals_excluded_even_for_tomorrow(self):
        self.capture.games["a4"][0]["scheduled_tip_utc"] = "2026-12-06T01:00:00Z"
        event = self.event | {"scheduled_tip_utc": "2026-12-07T20:00:00Z"}
        self.capture.games["g"] = [event]
        self.assertEqual(live.evaluate(event, self.capture, self.now)[0], "sparse_history")

    def test_legacy_schema_is_rejected(self):
        conn = sqlite3.connect(self.path)
        with conn:
            conn.execute("CREATE TABLE legacy (id INTEGER)")
        conn.close()
        with self.assertRaisesRegex(ValueError, "schema"):
            live.record(self.path, self.capture, persist=True, clock=lambda: self.now)

    def test_expiry_during_batch_rolls_back(self):
        cutoff = live.stamp(self.capture.observed_at) + timedelta(hours=72)
        live.register(self.path, self.capture, clock=lambda: self.now)
        values = iter((cutoff - timedelta(seconds=1), cutoff))
        with self.assertRaisesRegex(ValueError, "fresh"):
            live.record(self.path, self.capture, persist=True, clock=lambda: next(values))
        with sqlite3.connect(self.path) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM frozen_lock").fetchone(), (0,))
            self.assertEqual(conn.execute("SELECT count(*) FROM batch").fetchone(), (0,))
        conn.close()

    def test_two_registered_finals_score_once_and_later_dispute_stays_pending(self):
        from prospective_finals import OfficialCapture, normalize

        live.register(self.path, self.capture, clock=lambda: self.now - timedelta(seconds=1))
        live.record(self.path, self.capture, persist=True, clock=lambda: self.now)
        sources = {"g": {
            "a-athletics": {"organization": "a", "url": "https://a.example/results"},
            "b-athletics": {"organization": "b", "url": "https://b.example/results"},
        }}
        base = dict(game="g", home="a", away="b", neutral=False, division="NCAA-D1",
                    tipoff=self.event["scheduled_tip_utc"], status="final", home_points=80,
                    away_points=70, recorded_at="2026-12-06T22:00:00Z")
        stamp = "2026-12-06T22:05:00Z"
        rows = [normalize(base | {"source": issuer}, sources, stamp) for issuer in sources["g"]]
        after = lambda: datetime(2026, 12, 6, 23, tzinfo=timezone.utc)
        batch = OfficialCapture(stamp, "b" * 64, sources, rows[:1])
        result = live.settle(self.path, batch, clock=after)
        self.assertEqual(result["counts"]["pending"], 1)
        batch = OfficialCapture("2026-12-06T22:06:00Z", "c" * 64, sources, rows)
        scored = live.settle(self.path, batch, clock=after)
        self.assertEqual(scored["counts"]["scored"], 1)
        self.assertEqual(scored["paired_mae"], {
            model: abs(10 - forecast) for model, forecast in scored["example"]["predictions"].items()
        })
        self.assertEqual(scored, live.settle(self.path, batch, clock=after))
        correction = normalize(base | {"source": "b-athletics", "home_points": 82,
                                       "recorded_at": "2026-12-06T22:20:00Z"},
                               sources, "2026-12-06T22:21:00Z")
        result = live.settle(self.path, OfficialCapture("2026-12-06T22:21:00Z", "d" * 64,
                                                       sources, [correction]), clock=after)
        self.assertEqual(result["counts"]["scored"], 0)
        self.assertNotIn("paired_mae", result)
        self.assertEqual(result["pending_reasons"], {"conflicting_finals": 1})
        reverted = correction | {"recorded_at": "2026-12-06T22:22:00Z", "home_points": 80}
        result = live.settle(self.path, OfficialCapture("2026-12-06T22:25:00Z", "e" * 64,
                                                       sources, [reverted]), clock=after)
        self.assertEqual(result["pending_reasons"], {"conflicting_finals": 1})
        self.assertEqual(result["score_receipts"], 1)

    def test_settlement_readback_walks_batches_once_and_keeps_scoring_prefixes(self):
        from prospective_finals import OfficialCapture, normalize

        capture, event = self.capture, self.event
        capture.games["second"] = [event | {"game": "second", "scheduled_tip_utc": "2026-12-06T19:00:00Z"}]
        live.register(self.path, capture, clock=lambda: self.now - timedelta(seconds=1))
        live.record(self.path, capture, persist=True, clock=lambda: self.now)
        sources = {game: {
            "a-athletics": {"organization": "a", "url": "https://a.example/results"},
            "b-athletics": {"organization": "b", "url": "https://b.example/results"},
        } for game in ("second", "g")}
        seen = "2026-12-06T22:05:00Z"
        rows = {game: [normalize(
            dict(game=game, home="a", away="b", neutral=False, division="NCAA-D1",
                 tipoff=capture.games[game][0]["scheduled_tip_utc"], status="final",
                 home_points=80, away_points=70, recorded_at="2026-12-06T22:00:00Z", source=issuer),
            sources, seen) for issuer in sources[game]] for game in sources}
        after = lambda: datetime(2026, 12, 6, 23, tzinfo=timezone.utc)

        def settle(key, versions):
            return live.settle(self.path, OfficialCapture(seen, key * 64, sources, versions), clock=after)

        self.assertEqual(settle("b", rows["g"])["counts"]["scored"], 1)
        self.assertEqual(settle("c", rows["g"] + rows["second"])["counts"]["scored"], 2)
        # Same issuer and timestamp, different payload. Keep the conflict and earlier score receipt.
        result = settle("d", [rows["g"][0] | {"home_points": 85}] + rows["second"])
        self.assertEqual(result["counts"]["scored"], 1)
        self.assertEqual(result["score_receipts"], 2)
        self.assertEqual(result["pending_reasons"], {"conflicting_finals": 1})
        with patch.object(live, "registered_sources", wraps=live.registered_sources) as validate:
            self.assertEqual(live.readback(self.path), result)
        self.assertEqual(validate.call_count, 2)

        changed = {"g": sources["g"] | {"a-athletics": {
            "organization": "a", "url": "https://a.example/other",
        }}}
        for registry, message in (({}, "registered sources"), (changed, "registration changed")):
            with self.subTest(registry=registry), self.assertRaisesRegex(ValueError, message):
                live.settle(self.path, OfficialCapture(seen, "e" * 64, registry, rows["g"]), clock=after)
        self.assertEqual(live.readback(self.path), result)

    def test_refresh_reuses_denominator_and_never_replaces_lock(self):
        live.register(self.path, self.capture, clock=lambda: self.now - timedelta(seconds=1))
        first = live.record(self.path, self.capture, persist=True, clock=lambda: self.now)
        matches = dict(self.capture.games)
        matches["new"] = [self.event | {"game": "new", "scheduled_tip_utc": "2026-12-23T21:00:00Z"}]
        capture = live.Capture("2026-12-22T08:00:00Z", "b" * 64, matches, 13)
        now = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
        refreshed = live.record(self.path, capture, persist=True, clock=lambda: now)
        self.assertEqual(refreshed["counts"]["declared"], 2)
        self.assertEqual(refreshed["counts"]["locked"], 2)
        self.assertEqual(refreshed["example"], first["example"])
        self.assertEqual(refreshed["protocol_sha256"], first["protocol_sha256"])
        self.assertEqual(refreshed["locked_tip_elapsed_days"], 17)

    def test_write_once_guards_replacement(self):
        live.register(self.path, self.capture, clock=lambda: self.now - timedelta(seconds=1))
        live.record(self.path, self.capture, persist=True, clock=lambda: self.now)
        conn = live.connect(self.path, read_only=False)
        self.addCleanup(conn.close)
        for stmt in ("DELETE FROM frozen_lock", "UPDATE frozen_lock SET sha256 = 'later'",
                     "INSERT OR REPLACE INTO frozen_lock SELECT * FROM frozen_lock"):
            with self.subTest(statement=stmt):
                with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                    conn.execute(stmt)

    def test_unregistered_host_and_same_organization_are_rejected(self):
        from prospective_finals import normalize, registered_sources

        sources = {
            "a-athletics": {"organization": "a", "url": "https://a.example/results"},
            "b-athletics": {"organization": "a", "url": "https://b.example/results"},
        }
        with self.assertRaisesRegex(ValueError, "independence"):
            registered_sources(sources)
        sources["b-athletics"]["organization"] = "b"
        row = dict(game="g", home="a", away="b", neutral=False, division="NCAA-D1",
                   tipoff=self.event["scheduled_tip_utc"], status="final", home_points=80,
                   away_points=70, recorded_at="2026-12-06T22:00:00Z", source="a-athletics",
                   url="https://wrong.example/results")
        with self.assertRaisesRegex(ValueError, "host mismatch"):
            normalize(row, {"g": sources}, "2026-12-06T22:01:00Z")

"""Synthetic cases for the opt-in single-source official-final declaration policy.

All data here is a labelled synthetic fixture; no real source, capture or ledger is read.
"""

from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import prospective_receipt as live
from prospective_finals import OfficialCapture, decision, normalize, official_policy

# Digest of the two-issuer (v1) flow captured at product base 65eb8a7, before this change.
# File-hash-dependent receipt fields and settlement lock links are excluded from the digest.
V1_GOLDEN_SHA256 = "f755397497f2e6a7e915fded9fe57e38880f658587f566efe201da8a5151cc26"
TIP = "2026-12-06T20:00:00Z"
POLICY = official_policy("a-athletics", "a", "https://a.example/results")
ONE = {"g": {"a-athletics": {"organization": "a", "url": "https://a.example/results"}}}
TWO = {"g": ONE["g"] | {"b-athletics": {"organization": "b", "url": "https://b.example/results"}}}
AFTER = lambda: datetime(2026, 12, 6, 23, tzinfo=timezone.utc)


def fixture():
    games = {}
    for index in range(5):
        for team, points in (("a", 80), ("b", 66)):
            game = f"{team}{index}"
            games[game] = [dict(game=game, home=team, away="opponent", neutral=True,
                                scheduled_tip_utc=f"2026-12-0{index + 1}T12:00:00Z",
                                status="final", home_points=points, away_points=70)]
    event = dict(game="g", home="a", away="b", neutral=False, scheduled_tip_utc=TIP,
                 home_name="Synthetic A", away_name="Synthetic B", status="scheduled")
    games["g"] = [event]
    games["later"] = [event | dict(game="later", scheduled_tip_utc="2026-12-23T20:00:00Z")]
    return live.Capture("2026-12-06T07:00:00Z", "a" * 64, games, 12), event


def row(source="a-athletics", registry=ONE, observed="2026-12-06T22:50:00Z", **change):
    base = dict(game="g", home="a", away="b", neutral=False, division="NCAA-D1", tipoff=TIP,
                status="final", home_points=80, away_points=70, recorded_at="2026-12-06T22:00:00Z",
                source=source)
    policy = POLICY if registry is ONE else None
    return normalize(base | change, registry, observed, policy)


class FinalPolicyTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "fixture.sqlite"
        self.capture, self.event = fixture()
        self.now = datetime(2026, 12, 6, 8, tzinfo=timezone.utc)
        self.n = 0

    def start(self, policy=POLICY):
        live.register(self.path, self.capture, clock=lambda: self.now - timedelta(seconds=1),
                      official_policy=policy)
        live.record(self.path, self.capture, persist=True, clock=lambda: self.now)

    def settle(self, rows, registry=ONE, observed="2026-12-06T22:30:00Z", key=None):
        self.n += 1
        return live.settle(self.path, OfficialCapture(observed, key or f"{self.n:x}" * 64, registry, rows),
                           clock=AFTER)

    def counts(self):
        with closing(sqlite3.connect(self.path)) as conn:
            return [conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                    for t in ("official_batch", "settlement")]

    def test_both_policy_paths_on_one_synthetic_game(self):
        # New opt-in declaration: one pre-registered issuer is sufficient and is bound in the protocol.
        self.start()
        scored = self.settle([row()])
        self.assertEqual(scored["counts"]["scored"], 1)
        self.assertEqual(scored["official_policy"], POLICY)
        self.assertEqual(scored["paired_mae"], {
            m: abs(10 - p) for m, p in scored["example"]["predictions"].items()})
        self.assertEqual(live.readback(self.path), scored)
        # Old declaration: the same single-issuer evidence is not enough, and its summary has no policy key.
        legacy = self.path.with_name("legacy.sqlite")
        live.register(legacy, self.capture, clock=lambda: self.now - timedelta(seconds=1))
        live.record(legacy, self.capture, persist=True, clock=lambda: self.now)
        with self.assertRaisesRegex(ValueError, "two or more"):
            live.settle(legacy, OfficialCapture("2026-12-06T22:30:00Z", "9" * 64, ONE, [row()]), clock=AFTER)
        with self.assertRaisesRegex(ValueError, "two or more"):
            normalize(dict(game="g", home="a", away="b", neutral=False, division="NCAA-D1", tipoff=TIP,
                           status="final", home_points=80, away_points=70,
                           recorded_at="2026-12-06T22:00:00Z", source="a-athletics"),
                      ONE, "2026-12-06T22:05:00Z")
        self.assertNotIn("official_policy", live.readback(legacy))
        self.assertNotIn("official_policy", json.dumps(live.readback(legacy)))

    def test_old_cohort_keeps_two_issuers_and_rejects_policy_mutation(self):
        live.register(self.path, self.capture, clock=lambda: self.now - timedelta(seconds=1))
        with self.assertRaisesRegex(ValueError, "inconsistent declaration"):
            live.register(self.path, self.capture, official_policy=POLICY, clock=lambda: self.now)
        live.record(self.path, self.capture, persist=True, clock=lambda: self.now)
        both = [row("a-athletics", TWO), row("b-athletics", TWO)]
        self.assertEqual(self.settle(both[:1], TWO)["counts"]["scored"], 0)
        self.assertEqual(self.settle(both, TWO)["counts"]["scored"], 1)
        # A single-issuer registry or the policy's own registry is not accepted by an old cohort.
        with self.assertRaisesRegex(ValueError, "registration changed"):
            self.settle([row()], ONE)

    def test_new_policy_cannot_be_dropped_or_changed_after_declaration(self):
        self.start()
        other = official_policy("b-athletics", "b", "https://b.example/results")
        for changed in (None, other):
            with self.subTest(policy=changed), self.assertRaisesRegex(ValueError, "inconsistent declaration"):
                live.register(self.path, self.capture, official_policy=changed, clock=lambda: self.now)
        self.assertEqual(live.register(self.path, self.capture, official_policy=POLICY,
                                       clock=lambda: self.now)["official_policy"], POLICY)

    def test_invalid_policy_shapes_are_rejected_before_declaration(self):
        for bad in ({}, POLICY | {"extra": 1}, POLICY | {"version": "v2"}, POLICY | {"source": "A b"}, POLICY | {"source": None},
                    POLICY | {"organization": " "}, POLICY | {"url": "http://a.example/results"},
                    "a-athletics"):
            with self.subTest(policy=bad), self.assertRaises(ValueError):
                live.register(self.path, self.capture, official_policy=bad,
                              clock=lambda: self.now - timedelta(seconds=1))
        self.assertFalse(self.path.exists())

    def test_unregistered_authority_is_rejected(self):
        self.start()
        wrong = {"g": {"c-athletics": {"organization": "c", "url": "https://c.example/results"}}}
        other_url = {"g": {"a-athletics": {"organization": "a", "url": "https://a.example/other"}}}
        other_org = {"g": {"a-athletics": {"organization": "z", "url": "https://a.example/results"}}}
        for registry in (wrong, other_url, other_org, TWO):
            with self.subTest(registry=registry), self.assertRaisesRegex(ValueError, "pre-registered"):
                self.settle([row()], registry)
        with self.assertRaisesRegex(ValueError, "pre-registered"):
            normalize(
                dict(game="g", home="a", away="b", neutral=False, division="NCAA-D1", tipoff=TIP,
                     status="final", home_points=80, away_points=70,
                     recorded_at="2026-12-06T22:00:00Z", source="b-athletics"),
                TWO, "2026-12-06T22:05:00Z", POLICY)
        # Defensive: even a pre-built row from another issuer never scores under the policy.
        stray = row() | {"source": "b-athletics"}
        lock = {"event": {k: self.event[k] for k in ("game", "home", "away", "neutral")}
                | {"scheduled_tip_utc": TIP}, "locked_at": "2026-12-06T08:00:00Z"}
        self.assertEqual(decision(lock, [stray], POLICY), ("unregistered_official_source", None))
        self.assertEqual(self.counts(), [0, 0])

    def test_registry_change_after_lock_is_rejected_and_nothing_is_written(self):
        self.start()
        self.settle([row()])
        before = self.counts()
        changed = {"g": {"a-athletics": {"organization": "a", "url": "https://a.example/changed"}}}
        with self.assertRaisesRegex(ValueError, "pre-registered"):
            self.settle([row()], changed)
        self.assertEqual(self.counts(), before)

    def test_correction_trail_keeps_original_receipt_and_disputes_leave_scoreboard(self):
        self.start()
        first = self.settle([row()])
        with closing(live.connect(self.path, read_only=True)) as conn:
            original = live.documents(conn, "settlement")["g"]
        # Agreeing later revision from the same issuer: still one score receipt, still scored.
        again = self.settle([row(recorded_at="2026-12-06T22:10:00Z")])
        self.assertEqual(again["counts"]["scored"], 1)
        self.assertEqual(again["score_receipts"], 1)
        # A corrected score disputes the game: gone from the scoreboard, receipt and both versions retained.
        disputed = self.settle([row(recorded_at="2026-12-06T22:20:00Z", home_points=82)])
        self.assertEqual((disputed["counts"]["scored"], disputed["pending_reasons"]),
                         (0, {"conflicting_finals": 1}))
        self.assertNotIn("paired_mae", disputed)
        self.assertEqual(disputed["score_receipts"], 1)
        # Reverting the number never restores it, because the disputed version stays in the trail.
        reverted = self.settle([row(recorded_at="2026-12-06T22:22:00Z")])
        self.assertEqual(reverted["pending_reasons"], {"conflicting_finals": 1})
        conn = live.connect(self.path, read_only=True)
        try:
            self.assertEqual(live.documents(conn, "settlement")["g"], original)
        finally:
            conn.close()
        self.assertEqual(live.readback(self.path), reverted)
        self.assertEqual(first["counts"]["scored"], 1)

    def test_invalid_correction_to_non_final_leaves_scoreboard(self):
        self.start()
        self.assertEqual(self.settle([row()])["counts"]["scored"], 1)
        revised = normalize(dict(game="g", home="a", away="b", neutral=False, division="NCAA-D1",
                                 tipoff=TIP, status="scheduled", recorded_at="2026-12-06T22:15:00Z",
                                 source="a-athletics"), ONE, "2026-12-06T22:30:00Z", POLICY)
        result = self.settle([revised])
        self.assertEqual((result["counts"]["scored"], result["pending_reasons"], result["score_receipts"]),
                         (0, {"final_status_revised": 1}, 1))

    def test_retry_duplicate_and_stale_batches(self):
        self.start()
        first = self.settle([row()], key="b")
        batches = self.counts()
        # Exact retry of an ingested capture is idempotent: same summary, no new rows.
        self.assertEqual(self.settle([row()], key="b"), first)
        self.assertEqual(self.counts(), batches)
        # A new capture repeating the identical version is a duplicate: kept as a batch, no new revision or score.
        duplicate = self.settle([row()], key="c")
        self.assertEqual(duplicate, first)
        self.assertEqual(self.counts(), [batches[0] + 1, 1])
        # A stale capture with only an older, non-disputing view leaves the effective result unchanged.
        stale = self.settle([row(recorded_at="2026-12-06T21:59:00Z")], observed="2026-12-06T22:01:00Z")
        self.assertEqual(stale["counts"], first["counts"])
        # A late-arriving older conflicting version still disputes the game regardless of arrival order.
        older = self.settle([row(recorded_at="2026-12-06T21:58:00Z", home_points=79)],
                            observed="2026-12-06T22:02:00Z")
        self.assertEqual(older["pending_reasons"], {"conflicting_finals": 1})

    def test_scheduled_and_actual_pre_tip_semantics_are_unchanged(self):
        self.start()
        locked_at = "2026-12-06T08:00:00Z"
        lock = {"event": {"game": "g", "home": "a", "away": "b", "neutral": False,
                          "scheduled_tip_utc": TIP}, "locked_at": locked_at}
        early = row(recorded_at="2026-12-06T19:59:00Z")
        self.assertEqual(decision(lock, [early], POLICY), ("early_final", None))
        delayed = row(recorded_at="2026-12-06T20:20:00Z", actual_tip_utc="2026-12-06T20:30:00Z",
                      completed_at="2026-12-06T20:19:00Z")
        self.assertEqual(decision(lock, [delayed], POLICY)[0], "early_final")
        before_lock = row(actual_tip_utc="2026-12-06T07:59:00Z")
        self.assertEqual(decision(lock, [before_lock], POLICY),
                         ("actual_tip_at_or_before_lock", None))
        ok = row(actual_tip_utc="2026-12-06T20:05:00Z", completed_at="2026-12-06T21:30:00Z")
        self.assertEqual(decision(lock, [ok], POLICY), (None, 10))
        # The same rules apply through the ledger: an early final does not score.
        self.assertEqual(self.settle([early])["pending_reasons"], {"early_final": 1})
        self.assertEqual(self.counts()[1], 0)

    def test_v1_golden_parity_with_product_base(self):
        capture, event = fixture()
        out = {}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.sqlite"
            out["register"] = live.register(path, capture, clock=lambda: self.now - timedelta(seconds=1))
            out["lock"] = live.record(path, capture, persist=True, clock=lambda: self.now)
            base = dict(game="g", home="a", away="b", neutral=False, division="NCAA-D1",
                        tipoff=event["scheduled_tip_utc"], status="final", home_points=80,
                        away_points=70, recorded_at="2026-12-06T22:00:00Z")
            rows = [normalize(base | {"source": i}, TWO, "2026-12-06T22:05:00Z") for i in TWO["g"]]
            settle = lambda stamp, key, rs: live.settle(path, OfficialCapture(stamp, key * 64, TWO, rs),
                                                        clock=AFTER)
            out["half"] = settle("2026-12-06T22:05:00Z", "b", rows[:1])
            out["scored"] = settle("2026-12-06T22:06:00Z", "c", rows)
            correction = normalize(base | {"source": "b-athletics", "home_points": 82,
                                           "recorded_at": "2026-12-06T22:20:00Z"},
                                   TWO, "2026-12-06T22:21:00Z")
            out["disputed"] = settle("2026-12-06T22:21:00Z", "d", [correction])
            out["readback"] = live.readback(path)
            conn = sqlite3.connect(path)
            try:
                out["official_batch"] = conn.execute(
                    "SELECT key, document FROM official_batch ORDER BY rowid").fetchall()
                settlements = [json.loads(d) for (d,) in conn.execute("SELECT document FROM settlement")]
                out["protocol_sha"] = conn.execute("SELECT sha256 FROM protocol").fetchone()
            finally:
                conn.close()
        for doc in settlements:
            doc.pop("lock_sha256")
        out["settlement"] = settlements
        for key in ("lock", "half", "scored", "disputed", "readback"):
            example = out[key].get("example")
            if example:
                example.pop("receipt_sha256")
                example.pop("implementation_sha256")
            out[key].pop("receipt_set_sha256")
        for key in ("register", "lock", "half", "scored", "disputed", "readback"):
            self.assertNotIn("official_policy", out[key])
        digest = sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()
        self.assertEqual(digest, V1_GOLDEN_SHA256)

    def test_pinned_execution_plan_is_unchanged(self):
        self.assertEqual(live.fast_plan_sha256(), live.APPROVED_FAST_PLAN_SHA256)
        self.assertEqual(live.model_digest(live.implementation()), live.APPROVED_FAST_PLAN_CONFIG_SHA256)


if __name__ == "__main__":
    unittest.main()

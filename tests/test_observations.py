import sqlite3
import unittest

from observations import Archive, observe, open_ledger, replay


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.db = open_ledger(":memory:")
        self.addCleanup(self.db.close)

    def add(self, hour, status, source="acc", game="fixture"):
        return observe(
            self.db, game=game, source=source, url=f"https://{source}.example/game",
            observed_at=f"2026-12-03T{hour:02d}:00:00Z",
            tipoff="2026-12-04T00:00:00Z" if status == "scheduled" else None,
            status=status,
        )

    def test_a_b_a_and_strict_observation_boundary(self):
        for hour, state in enumerate(["scheduled", "postponed", "scheduled"], 1):
            self.add(hour, state)
        self.assertEqual(replay(self.db, "fixture", "2026-12-03T03:00:00Z")["status"], "postponed")
        self.assertEqual(replay(self.db, "fixture", "2026-12-03T04:00:00Z")["status"], "scheduled")
        self.assertEqual(self.db.execute("SELECT count(*) FROM observation").fetchone()[0], 3)

    def test_duplicate_retry_is_idempotent_and_cannot_overwrite(self):
        self.assertEqual(self.add(1, "scheduled"), self.add(1, "scheduled"))
        with self.assertRaises(ValueError):
            self.add(1, "postponed")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE observation SET status='postponed'")

    def test_conflicting_and_stale_sources_do_not_make_recommendation(self):
        self.add(1, "scheduled")
        self.add(2, "postponed", source="team")
        self.assertEqual(replay(self.db, "fixture", "2026-12-03T03:00:00Z")["status"], "conflict")
        self.assertEqual(replay(self.db, "fixture", "2026-12-07T03:00:00Z")["status"], "stale")
        self.assertEqual(replay(self.db, "fixture", "2026-12-03T01:00:00Z")["status"], "no_evidence")

    def test_archive_does_not_backdate_final(self):
        archive = Archive.load()
        self.assertEqual(archive.before("2021-01-08")["status"], "no_evidence")
        self.assertEqual(archive.before("2021-01-09")["status"], "postponed")
        self.assertEqual(archive.before("2021-02-24")["status"], "rescheduled")
        self.assertEqual(archive.before("2021-03-03")["status"], "rescheduled")
        self.assertEqual(archive.before("2021-03-04")["status"], "final")

    def test_unknown_tipoff_and_past_tip_are_distinct(self):
        observe(self.db, game="tbd", source="acc", url="https://acc.example/game",
                observed_at="2026-12-03T01:00:00Z", tipoff=None, status="scheduled")
        self.add(2, "scheduled")
        self.assertEqual(replay(self.db, "tbd", "2026-12-03T02:00:00Z")["status"], "tipoff_unknown")
        self.assertEqual(replay(self.db, "fixture", "2026-12-04T00:00:00Z")["status"],
                         "tipoff_passed_without_verified_final")
        with self.assertRaises(ValueError):
            observe(self.db, game="fixture", source="acc", url="https://acc.example/game",
                    observed_at="2026-12-03T23:00:00Z", tipoff="2026-12-04T00:00:00Z",
                    status="final", home_points=60, away_points=55)

    def test_rejected_batch_is_atomic(self):
        import json
        from contextlib import closing
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from observations import ingest_jsonl
        with TemporaryDirectory() as tmp:
            db, source = (Path(tmp) / name for name in ("ledger.sqlite", "source.jsonl"))
            base = {"game": "first", "source": "acc", "url": "https://acc.example/game",
                    "tipoff": None, "status": "scheduled"}
            captured = "2026-12-03T02:00:00Z"
            source.write_text(json.dumps(base))
            ingest_jsonl(db, source, captured)
            source.write_text(json.dumps(dict(base, game="second")) + "\n" +
                              json.dumps(dict(base, status="postponed")))
            with self.assertRaisesRegex(ValueError, "cannot overwrite"):
                ingest_jsonl(db, source, captured)
            with closing(open_ledger(db, read_only=True)) as ledger:
                self.assertEqual(ledger.execute("SELECT count(*) FROM observation").fetchone()[0], 1)

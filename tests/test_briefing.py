import io
import json
import subprocess
import sys
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


class BriefingTest(unittest.TestCase):
    def run_cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "app.py", *args], cwd=ROOT, capture_output=True
        )
        self.assertEqual(result.returncode, code, result.stderr.decode())
        return result

    def test_pregame_evidence_and_reproducibility(self):
        first = self.run_cli("brief")
        self.assertEqual(first.stdout, self.run_cli("brief").stdout)
        report = json.loads(first.stdout)
        self.assertEqual(report["cutoff"], "2025-03-20T19:15:00Z")
        mcneese, clemson = report["teams"]
        self.assertEqual(mcneese["form"]["source_ids"], ["syn-m2-pre", "syn-m1"])
        self.assertEqual(mcneese["form"]["wins"], 1)
        self.assertEqual(mcneese["conference"]["source_ids"], ["syn-m1"])
        self.assertEqual(clemson["form"]["source_ids"], ["syn-c1"])
        self.assertEqual(clemson["conference"]["status"], "no_evidence")

    def test_pregame_evidence_counterfactual_pair(self):
        import app
        import briefing

        synthetic_fixture = json.loads(briefing.FIXTURE.read_text(encoding="utf-8"))

        def run_brief(games):
            document = {**synthetic_fixture, "games": games}
            fixture = Mock(spec=Path)
            fixture.read_text.return_value = json.dumps(document)
            with patch.object(briefing, "FIXTURE", fixture), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(app.main(["brief"]), 0)
            return output.getvalue()

        games = synthetic_fixture["games"]
        baseline = run_brief(games)
        self.assertNotIn("syn-m3", baseline)
        with self.subTest(change="score revisions available at or after tipoff"):
            revised_games = [
                {**game, "points_for": 40}
                if game["source_id"] in {"syn-m2-tip", "syn-m2-post"} else game
                for game in games
            ]
            self.assertEqual(run_brief(revised_games), baseline)

        with self.subTest(change="outcome of a game completed after tipoff"):
            late_game = {
                "source_id": "syn-m4",
                "game_id": "m4",
                "team": "McNeese",
                "completed_at": "2025-03-20T21:00:00Z",
                "available_at": "2025-03-20T21:05:00Z",
                "points_for": 80,
                "points_against": 50,
                "conference": True,
            }
            self.assertEqual(run_brief([*games, late_game]), baseline)
            self.assertEqual(run_brief([*games, {**late_game, "points_for": 40}]), baseline)

        with self.subTest(change="new game available before tipoff"):
            new_game = {
                "source_id": "syn-m3",
                "game_id": "m3",
                "team": "McNeese",
                "completed_at": "2025-03-18T02:00:00Z",
                "available_at": "2025-03-18T02:05:00Z",
                "points_for": 70,
                "points_against": 60,
                "conference": True,
            }
            updated = json.loads(run_brief([*games, new_game]))
            mcneese = next(team for team in updated["teams"] if team["team"] == "McNeese")
            expected = ["syn-m3", "syn-m2-pre", "syn-m1"]
            self.assertEqual(mcneese["form"]["source_ids"], expected)
            self.assertEqual([game["source_id"] for game in mcneese["evidence"]], expected)

    def test_strict_revision_visibility(self):
        from briefing import fixture_store, parse_utc

        with fixture_store() as store:
            for instant, expected in [
                ("19:14:59", ["syn-m2-old", "syn-m1"]),
                ("19:15:00", ["syn-m2-pre", "syn-m1"]),
                ("19:15:01", ["syn-m2-tip", "syn-m1"]),
                ("20:00:00", ["syn-m2-tip", "syn-m1"]),
                ("20:00:01", ["syn-m2-post", "syn-m1"]),
            ]:
                with self.subTest(instant=instant):
                    games = store.visible_games("McNeese", parse_utc(f"2025-03-20T{instant}Z"))
                    self.assertEqual([game.source_id for game in games], expected)

    def test_baseline_scores_against_fixed_labels(self):
        result = json.loads(self.run_cli("compare").stdout)
        self.assertEqual(result["point_in_time"], {"correct": 4, "total": 4})
        self.assertEqual(result["date_only_latest"], {"correct": 2, "total": 4})

    def test_empty_and_invalid_requests(self):
        report = json.loads(self.run_cli("brief", "--before", "2025-03-01T00:00:00Z").stdout)
        for team in report["teams"]:
            for split in ("form", "conference"):
                self.assertEqual(team[split]["status"], "no_evidence")
                self.assertEqual(team[split]["source_ids"], [])
                self.assertIsNone(team[split]["wins"])
        for value in ("2025-03-20", "2025-03-20T19:15:01Z"):
            result = self.run_cli("brief", "--before", value, code=2)
            self.assertEqual(result.stdout, b"")
            self.assertIn(b"error:", result.stderr)

    def test_uncertain_latest_revision_does_not_resurrect_old_evidence(self):
        from dataclasses import replace

        from briefing import FixtureGame, open_store, parse_utc

        old = FixtureGame(
            "old", "game", "McNeese", "2025-03-01T10:00:00Z",
            "2025-03-01T11:00:00Z", 70, 60, True,
        )
        new = replace(old, source_id="new", available_at="2025-03-20T19:14:59.5Z")
        cutoff = parse_utc("2025-03-20T19:15:00Z")
        for revisions in (
            [replace(new, completed_at="2025-03-01")],
            [replace(new, completed_at="2025-03-20T19:15:00Z")],
            [new, replace(new, source_id="tied")],
        ):
            with self.subTest(revisions=revisions), open_store([old, *revisions]) as store:
                self.assertEqual(store.visible_games("McNeese", cutoff), [])
        with open_store([old, new]) as store:
            self.assertEqual(store.visible_games("McNeese", cutoff)[0].source_id, "new")

    def test_evidence_store_rejects_blank_or_nontext_source_ids(self):
        import sqlite3
        from dataclasses import replace

        from briefing import EvidenceStore, FixtureGame

        good = FixtureGame("syn-good", "m1", "McNeese", "2025-03-01T10:00:00Z",
                           "2025-03-01T11:00:00Z", 70, 60, True)
        for value in ("", " \t\n", None, 42):
            with self.subTest(ingest=value), closing(sqlite3.connect(":memory:")) as db:
                with self.assertRaisesRegex(ValueError, "source ID"):
                    EvidenceStore(db, [replace(good, source_id=value)])
        for value in ("", " \t\n", None, 42):
            with self.subTest(raw=value), closing(sqlite3.connect(":memory:")) as db:
                EvidenceStore(db, [])
                row = good.sql_row()
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("INSERT INTO revisions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                               (value, *row[1:]))

    def test_evidence_store_blocks_nonnormalized_raw_timestamps(self):
        import sqlite3

        from briefing import EvidenceStore, FixtureGame

        good = FixtureGame("syn-good", "m1", "McNeese", "2025-03-01T10:00:00Z",
                           "2025-03-01T11:00:00Z", 70, 60, True)
        for timestamp in ("2025-03-01", "2025-03-01T11:00:00",
                          "2025-02-30T11:00:00.000000Z"):
            with self.subTest(timestamp=timestamp), closing(sqlite3.connect(":memory:")) as db:
                EvidenceStore(db, [])
                row = good.sql_row()
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("INSERT INTO revisions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                               (*row[:4], timestamp, *row[5:]))

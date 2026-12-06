"""Synthetic regressions for the scouting-story adapter; the cohort demo is fixture data, not live evidence."""
import copy
import importlib.util
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest

from cohort import capture, declare, demo, demo_spec, lock, open_cohort, report, settle

ROOT = Path(__file__).resolve().parents[1]
BASE = datetime(2030, 1, 1, tzinfo=timezone.utc)
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def clock(days=0, hours=0, seconds=0):
    return lambda: BASE + timedelta(days=days, hours=hours, seconds=seconds)


def load_adapter():
    spec = importlib.util.spec_from_file_location("build_scouting_story", ROOT / "showcase" / "build_scouting_story.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def history(neutral_first=False):
    rows = []
    for team, margin in (("syn-home", 10), ("syn-away", 2)):
        for i in range(5):
            rows.append({"game": f"{team}-prior-{i}", "home": team, "away": f"syn-opponent-{i}", "division": "NCAA-D1",
                         "neutral": False, "tipoff": (BASE - timedelta(days=6 - i)).strftime(STAMP), "source": "synthetic",
                         "status": "final", "home_points": 70 + margin, "away_points": 70})
    return rows


class CohortEdgeRegressions(unittest.TestCase):
    """Existing frozen cohort behavior the adapter relies on (:memory: only)."""

    def setUp(self):
        self.spec = demo_spec(BASE)
        self.spec["sources"]["other"] = {"url": "https://other.example/result", "authorization": "Synthetic"}
        self.db = open_cohort(":memory:")
        self.addCleanup(self.db.close)
        declare(self.db, self.spec, mode="fixture", clock=clock())

    def row(self, game="syn-00", status="scheduled", **changes):
        match = next(g for g in self.spec["games"] if g["game"] == game)
        row = {**match, "source": "synthetic", "status": status}
        if status == "final":
            row.update(home_points=80, away_points=75)
        row.update(changes)
        return row

    def test_neutral_source_conflict(self):
        # A cohort game cannot be captured with a neutral flag that contradicts the declaration.
        with self.assertRaisesRegex(ValueError, "identity"):
            capture(self.db, [self.row(neutral=True)], clock=clock(hours=1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM cohort_receipt").fetchone()[0], 0)
        # Two sources disagreeing on neutral for a history game make that history ambiguous: skipped, never guessed.
        capture(self.db, history() + [self.row()], clock=clock(hours=1))
        capture(self.db, [{**history()[0], "source": "other", "neutral": True}], clock=clock(hours=2))
        self.assertEqual(lock(self.db, "syn-00", clock=clock(hours=3))["reason"], "ambiguous_history")

    def test_duplicates(self):
        with self.assertRaisesRegex(ValueError, "one state"):
            capture(self.db, [self.row(), self.row()], clock=clock(hours=1))
        capture(self.db, [self.row()], clock=clock(hours=1))
        with self.assertRaisesRegex(ValueError, "already captured"):
            capture(self.db, [self.row()], clock=clock(hours=1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM cohort_receipt").fetchone()[0], 1)
        dup = copy.deepcopy(self.spec)
        dup["games"][1] = {**dup["games"][0], "game": "syn-dup"}
        with closing(open_cohort(":memory:")) as db, self.assertRaisesRegex(ValueError, "duplicate matchup"):
            declare(db, dup, mode="fixture", clock=clock())

    def test_leak_after_lock_cannot_change_frozen_pair(self):
        capture(self.db, history() + [self.row()], clock=clock(hours=1))
        frozen = lock(self.db, "syn-00", clock=clock(hours=2))
        leak = history()[0]
        leak["home_points"] = 999
        capture(self.db, [leak], clock=clock(days=2))
        again = report(self.db, clock=clock(days=2, seconds=1))["games"][0]["lock"]
        self.assertEqual(again, frozen)
        late = copy.deepcopy(self.spec)
        late["baseline_evidence"]["games"][0]["tipoff"] = "2030-01-01T00:00:00Z"
        with closing(open_cohort(":memory:")) as db, self.assertRaisesRegex(ValueError, "precede"):
            declare(db, late, mode="fixture", clock=clock())

    def test_reschedule_voids_instead_of_scoring(self):
        capture(self.db, history() + [self.row()], clock=clock(hours=1))
        lock(self.db, "syn-00", clock=clock(hours=2))
        capture(self.db, [self.row(status="postponed", tipoff=None)], clock=clock(hours=3))
        capture(self.db, [self.row(status="final")], clock=clock(days=2))
        self.assertEqual(settle(self.db, "syn-00", clock=clock(days=2, seconds=1))["status"], "void_schedule_changed")
        result = report(self.db, clock=clock(days=3))
        self.assertEqual(result["counts"]["void_schedule_changed"], 1)
        self.assertEqual(result["coverage"]["scored"], 0)
        self.assertIsNone(result["paired"])


class StoryAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = load_adapter()
        with closing(open_cohort(":memory:")) as db:
            cls.report = demo(db)
        cls.story = cls.adapter.story(cls.report)

    def test_exact_denominators_and_metrics_reuse_report(self):
        self.assertTrue(self.story["fixture"])
        self.assertEqual(self.story["funnel"], {
            "declared": 50, "locked": 49, "skipped": 1, "scored": 47,
            "skipReasons": {"missing_schedule": 1}, "voidScheduleChanged": 1, "requiresReview": 1})
        f = self.story["funnel"]
        self.assertEqual(f["locked"] + f["skipped"], f["declared"])
        self.assertEqual(f["scored"] + f["voidScheduleChanged"] + f["requiresReview"], f["locked"])
        self.assertEqual(self.story["paired"], {
            "n": 47, "candidateMae": self.report["paired"]["mae"]["candidate"],
            "baselineMae": self.report["paired"]["mae"]["home_edge"]})
        self.assertEqual(self.story["paired"]["baselineMae"], 3)
        self.assertAlmostEqual(self.story["paired"]["candidateMae"], 1.995744680851064, places=12)

    def test_game_times_and_receipts_precede_cutoffs(self):
        game = self.story["game"]
        self.assertEqual((game["candidate"], game["baseline"], game["actual"]), (6.6, 2.0, 5))
        self.assertLess(game["lockedAt"], game["tipoff"])
        self.assertGreater(game["settledAt"], game["tipoff"])
        pre = [s for s in game["sources"] if s["id"] in self.story["receipts"]["lock"]]
        self.assertTrue(pre)
        self.assertTrue(all(s["observedAt"] < game["lockedAt"] for s in pre))
        post = [s for s in game["sources"] if s["id"] in self.story["receipts"]["outcome"]]
        self.assertTrue(all(s["observedAt"] > game["tipoff"] for s in post))
        self.assertTrue(all(isinstance(s["id"], str) and s["id"] for s in game["sources"]))

    def test_rendered_file_is_deterministic_and_labeled(self):
        text = self.adapter.render()
        self.assertTrue(text.startswith("// Generated by python3 showcase/build_scouting_story.py"))
        self.assertIn("window.SCOUTING_STORY = ", text)
        self.assertEqual(text, self.adapter.render())
        self.assertIn('"fixture":true', text)



class BuilderImportRegressions(unittest.TestCase):
    def test_direct_scripts_use_the_local_showcase_package(self):
        with TemporaryDirectory() as folder:
            unrelated = Path(folder) / "showcase"
            unrelated.mkdir()
            (unrelated / "__init__.py").touch()
            for script in ("build_field.py", "build_scouting_story.py"):
                with self.subTest(script=script):
                    result = subprocess.run(
                        [sys.executable, "-B", str(ROOT / "showcase" / script), "--check"],
                        cwd=folder, env=os.environ | {"PYTHONPATH": folder},
                        capture_output=True, text=True, timeout=20,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()

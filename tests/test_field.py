import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from field import backtest, load_capture

ROOT = Path(__file__).resolve().parents[1]


class FieldReportTest(unittest.TestCase):
    def cli(self, *args, code=0):
        run = subprocess.run([sys.executable, "-B", "app.py", *args], cwd=ROOT, capture_output=True)
        self.assertEqual(run.returncode, code, run.stderr.decode())
        return run

    def test_field_entrypoint_separates_pregame_aggregate_postgame_and_schedule(self):
        data = json.loads(self.cli("field").stdout)
        history = data["historical"]
        self.assertEqual([(row["wins"], row["losses"]) for row in history["pregame"]], [(27, 6), (27, 6)])
        self.assertEqual(history["result"]["winner_points"], 69)
        self.assertEqual(len(data["schedule"]), 44)
        matchup = next(g for g in data["schedule"] if (g["away"], g["home"]) == ("Le Moyne", "Clemson"))
        self.assertEqual(matchup["tipoff"], "2026-12-06T18:00:00Z")
        self.assertEqual(len(matchup["sources"]), 3)
        self.assertNotIn("result", matchup)
        duke = next(g for g in data["schedule"] if g["away"] == "Duke")
        self.assertIsNone(duke["tipoff"])
        self.assertEqual([(t["overall"]["wins"], t["overall"]["losses"]) for t in data["teams"]], [(4, 5), (4, 6)])

    def test_walk_forward_does_not_leak_same_or_later_day_rows_and_uses_paired_sample(self):
        capture = load_capture()
        result = json.loads(self.cli("backtest").stdout)
        self.assertEqual(result["actual_sample"], 13)
        self.assertEqual(result["scores"], {"rolling_three": 20.44, "season_to_date": 17.17, "zero_margin": 13.77})
        records = {row["id"]: row for row in capture["finals"]}
        for row in result["predictions"]:
            for feature in row["season_feature_ids"]:
                self.assertEqual(records[feature]["team"], row["team"])
                self.assertLess(records[feature]["game_date"], row["game_date"])
            self.assertEqual(row["feature_ids"], row["season_feature_ids"][-3:])
        baseline = result["predictions"][0]
        altered = copy.deepcopy(capture)
        for game in altered["finals"]:
            if game["game_date"] >= baseline["game_date"]:
                game["points_for"] += 100
        changed = backtest(altered)["predictions"][0]
        self.assertNotEqual(changed["actual_margin"], baseline["actual_margin"])
        self.assertEqual(changed["rolling_three"], baseline["rolling_three"])
        self.assertEqual(changed["season_to_date"], baseline["season_to_date"])

    def test_capture_rejects_malformed_official_evidence_link(self):
        capture = load_capture()
        first_source = next(iter(capture["sources"]))
        capture["sources"][first_source] = capture["sources"][first_source] + " "
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "capture.json"
            path.write_text(json.dumps(capture), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_capture(path)

    def test_refresh_validates_alternate_capture(self):
        capture = load_capture()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "capture.json"
            path.write_text(json.dumps(capture), encoding="utf-8")
            self.assertEqual(json.loads(self.cli("field", "--capture", str(path)).stdout)["observed_at"], capture["observed_at"])
            capture["schedule"][0]["result"] = "unsupported"
            path.write_text(json.dumps(capture), encoding="utf-8")
            bad = self.cli("field", "--capture", str(path), code=2)
            self.assertEqual(bad.stdout, b"")
            self.assertIn(b"invalid source capture", bad.stderr)

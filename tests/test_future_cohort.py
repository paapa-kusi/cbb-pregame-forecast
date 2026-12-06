"""Synthetic operator workflow using the real forecast subprocess and file loaders."""
from contextlib import closing
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import prospective_receipt as live


class FutureCohortTests(unittest.TestCase):
    def test_approved_lifecycle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copy(live.ROOT / "app.py", root)
            shutil.copy(live.ROOT / "next_event_receipt.py", root)
            producer = (live.ROOT / "prospective_receipt.py").read_text()
            fields = sorted(live.REQUIRED | {"HomeTeam", "AwayTeam", "SeasonType"})
            capture = root / "synthetic.csv"
            with capture.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fields)
                writer.writeheader()
                for i in range(6):
                    writer.writerow(dict(Id=str(i+1), StartDate=f"2031-01-0{i+1}T20:00:00Z",
                        Status="scheduled" if i == 5 else "final", HomeTeamId="1", AwayTeamId="2",
                        HomeTeam="Fixture A", AwayTeam="Fixture B", SeasonType="regular",
                        HomePoints="0" if i == 5 else "80", AwayPoints="0" if i == 5 else "70",
                        StartTimeTbd="false", NeutralSite="false", HomeConference="X", AwayConference="Y"))
            def checksum(path):
                return hashlib.sha256(path.read_bytes()).hexdigest()

            refresh = root / "refresh.csv"
            refresh.write_bytes(capture.read_bytes() + b"\r\n")

            registry = {"6": {"fixture": {"organization": "Fixture", "url": "https://fixture.example/final"}}}
            artifacts = []
            for i in (1, 2):
                path = root / f"synthetic-{i}.jsonl"
                path.write_text(json.dumps(dict(game="6", home="1", away="2", neutral=False,
                    division="NCAA-D1", tipoff="2031-01-06T20:00:00Z", status="final",
                    source="fixture", home_points=79+i, away_points=70,
                    recorded_at=f"2031-01-06T22:0{i}:00Z")) + "\n")
                artifacts.append((str(path), f"2031-01-06T22:1{i}:00Z", checksum(path), registry))
            # Install fixture-only approvals in this disposable producer copy.
            setup = f"""
FUTURE_COHORT = CohortApproval("fixture-2031", "2031-01-06T09:00:00Z", "2031-01-07T00:00:00Z",
    dict(version="single-official-source-v1", source="fixture", **{registry['6']['fixture']!r}),
    [(Path("synthetic.csv"), "2031-01-06T07:00:00Z", "{checksum(capture)}"),
     (Path("refresh.csv"), "2031-01-06T08:02:00Z", "{checksum(refresh)}")],
    [(Path(p), t, h, r) for p,t,h,r in {artifacts!r}])
second = lambda clock: stamp(os.environ["FIXTURE_CLOCK"])
"""
            script = root / "prospective_receipt.py"
            def cli(command, clock, *options, expected=0):
                result = subprocess.run([sys.executable, "-B", "app.py", "forecast", command,
                    "--cohort", "future", "--capture-dir", str(root), *options], cwd=root,
                    capture_output=True, env=os.environ | {"PYTHONPATH": str(live.ROOT),
                    "FIXTURE_CLOCK": "2031-01-06T" + clock + ":00Z"})
                self.assertEqual(result.returncode, expected, result.stderr)
                if expected == 0:
                    return json.loads(result.stdout)

            private = root / "private-data"
            private.mkdir()
            historical = private / live.DB_NAME
            historical.write_bytes(b"synthetic historical sentinel")
            script.write_text(producer)
            cli("declare", "08:00", expected=1)
            self.assertEqual(list(private.iterdir()), [historical])
            configured = producer.replace('if __name__ == "__main__":', setup + '\nif __name__ == "__main__":')
            script.write_text(configured)
            for command in ("settle", "lock"):
                with self.subTest(before_declaring=command):
                    cli(command, "08:00", expected=1)
                    self.assertEqual(list(private.iterdir()), [historical])
                (private / "paired-prospective-future.sqlite").unlink(missing_ok=True)
            self.assertEqual(cli("dry-run", "08:00")["counts"]["declared"], 1)
            cli("declare", "08:00", "--approved-capture", "2", expected=1)
            declared = cli("declare", "08:00")
            self.assertEqual(declared["cohort_id"], "fixture-2031")
            lock = cli("lock", "08:01")
            self.assertEqual(lock["cohort_start"], "2031-01-06T09:00:00Z")
            self.assertEqual(lock["counts"]["locked"], 1)
            db = next(p for p in private.iterdir() if p != historical)
            def rows(table):
                with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
                    return conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()

            locked_bytes = db.read_bytes()
            for changed in ("2031-01-06T07:01:00Z", checksum(refresh)):
                pin = "2031-01-06T07:00:00Z" if ":" in changed else checksum(capture)
                script.write_text(configured.replace(pin, changed, 1))
                for command, options in (("readback", ()), ("lock", ("--approved-capture", "2")), ("settle", ())):
                    with self.subTest(changed_pin=pin, existing_operation=command):
                        cli(command, "23:00" if command == "settle" else "08:03", *options, expected=1)
                        self.assertEqual(db.read_bytes(), locked_bytes)
            script.write_text(configured)

            frozen = rows("frozen_lock")
            self.assertEqual(json.loads(frozen[0][1])["cohort_id"], declared["cohort_id"])
            scored = cli("settle", "23:00")
            self.assertEqual(scored["counts"]["scored"], 1)
            previous = {t: rows(t) for t in live.TABLES}
            self.assertEqual(cli("settle", "23:01"), scored)
            corrected = cli("settle", "23:02", "--approved-official", "2")
            self.assertEqual(corrected["counts"]["scored"], 0)
            self.assertEqual(corrected["pending_reasons"], {"conflicting_finals": 1})
            self.assertEqual(corrected["score_receipts"], 1)
            self.assertNotIn("paired_mae", corrected)
            before = checksum(db)
            self.assertEqual(cli("readback", "23:03"), corrected)
            self.assertEqual(checksum(db), before)
            for table, prior in previous.items():
                current = rows(table)
                self.assertEqual(current[:len(prior)], prior)
                self.assertEqual(len(current), len(prior) + (table == "official_batch"))
            self.assertEqual(historical.read_bytes(), b"synthetic historical sentinel")

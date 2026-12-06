"""Synthetic fixtures for paired historical audits."""
import csv
from dataclasses import replace
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import frozen_retrospective_audit
import historical
import results_pass_audit


class HistoricalAuditTests(unittest.TestCase):
    def test_paired_errors_use_only_prior_days_and_keep_exact_game_order(self):
        split = frozen_retrospective_audit.SPLIT
        games = [historical.Game(str(i), split - timedelta(days=5 - i), "1", "2", 10, i != 4)
                 for i in range(5)]
        games += [
            historical.Game("7", split + timedelta(days=1), "1", "2", 10, False),
            historical.Game("6", split, "1", "2", -20, True),
            historical.Game("5", split, "1", "2", 30, True),
            historical.Game("8", split, "1", "3", 15, False),
        ]
        rows = frozen_retrospective_audit.paired_errors(games)
        self.assertEqual([game.id for game, _, _ in rows], ["5", "6", "7"])
        self.assertEqual([incumbent for _, incumbent, _ in rows], [20.0, 30.0, 11.0])
        self.assertAlmostEqual(30 - rows[0][2], rows[1][2] - 20)
        self.assertAlmostEqual(rows[2][2], 8.69776)

        # The sparse hosted game on the split day supplies an edge only for the next day.
        games[4] = replace(games[4], neutral=True)
        self.assertEqual(
            [game.id for game, _, _ in frozen_retrospective_audit.paired_errors(games)], ["7"]
        )

    def test_incumbent_training_does_not_rescan_site_margins(self):
        split = date(2025, 1, 1)
        games = [
            historical.Game(str(i), split - timedelta(days=20 - i), "1", "2", 10, False)
            for i in range(20)
        ]
        with patch.object(historical, "mean", wraps=historical.mean) as site_mean:
            self.assertEqual(historical.walk_forward(games, split), [])
        site_mean.assert_not_called()

    def test_synthetic_archive_audit_bytes_match_baseline(self):
        split = frozen_retrospective_audit.SPLIT
        with TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "cbbd-season-2025-capped.csv"
            with archive.open("w", encoding="utf-8", newline="") as stream:
                fields = sorted(historical.REQUIRED | {"HomeTeam", "AwayTeam"})
                writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                for i in range(800):
                    day = split + timedelta(days=i - 5 if i < 5 else (i - 5) // 35)
                    example = i == 705
                    writer.writerow({
                        "Id": i, "StartDate": f"{day}T12:00:00Z", "Status": "final",
                        "HomeTeamId": "1", "AwayTeamId": "2", "StartTimeTbd": "false",
                        "HomePoints": 106 if example else 90 + i % 17 + (i % 17 >= 9),
                        "AwayPoints": 100 if example else 99,
                        "NeutralSite": "true" if i % 3 else "false",
                        "HomeConference": "A", "AwayConference": "A" if i % 2 else "B",
                        "HomeTeam": "Kentucky" if example else "Synthetic Home",
                        "AwayTeam": "Florida" if example else "Synthetic Away",
                    })
            manifest = root / "data" / "historical-pilot-summary.json"
            manifest.parent.mkdir()
            manifest.write_text(json.dumps(historical.report([archive], split)), encoding="utf-8")
            with patch.multiple(results_pass_audit, DATA=root, __file__=str(root / "results_pass_audit.py")):
                results = results_pass_audit.retrospective()
                frozen = frozen_retrospective_audit.audit()

        self.assertEqual(results["n"], 795)
        self.assertIsNotNone(results["example"])
        self.assertEqual(frozen["walk_forward"]["pairs"], 795)
        outputs = [
            json.dumps(results, sort_keys=True) + "\n",
            json.dumps(frozen, indent=2, sort_keys=True, allow_nan=False) + "\n",
        ]
        # Python 3.12 changed float summation in the frozen bootstrap.
        frozen_digest = (
            "439dfdea02b80b0dcc3c9f3849466abe76096c363c9adf797fe526299fdb98de"
            if sys.version_info < (3, 12)
            else "b7be3cf2dc412c1b811160df8c36e65d370dc396c85c30ff5a82869ca66726c4"
        )
        self.assertEqual([sha256(output.encode()).hexdigest() for output in outputs], [
            "6132b0a5e03d202dd5cf2b79cc5450f68e0a8fb32f907cbe82805cc364af67fe",
            frozen_digest,
        ])

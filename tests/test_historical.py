import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from datetime import date

from historical import Game, load_exports, walk_forward

class HistoricalTests(unittest.TestCase):
    def test_current_day_is_held_back_as_a_group(self):
        games = [Game(str(n), date(2025, 1, day), "1", "2", margin, False)
                 for n, (day, margin) in enumerate([(1, 3), (2, 5), (3, 20), (3, -30)])]
        a = walk_forward(games, date(2025, 1, 3), min_history=2)
        games[-1] = Game("3", date(2025, 1, 3), "1", "2", 200, False)
        b = walk_forward(games, date(2025, 1, 3), min_history=2)
        self.assertEqual(a[0].predictions, b[0].predictions)
        self.assertEqual(a[0].predictions, a[1].predictions)
        self.assertEqual(a[0].predictions["home_edge"], 4)

    def test_manifest_hashes_the_exact_bytes_that_were_parsed(self):
        captured = (
            b"Id,StartDate,Status,HomeTeamId,AwayTeamId,HomePoints,AwayPoints,"
            b"NeutralSite,StartTimeTbd,HomeConference,AwayConference\r\n"
            b"1,2025-01-01T12:00:00Z,final,1,2,80,70,false,false,A,B\r\n"
        )
        real_reader = csv.DictReader
        with TemporaryDirectory() as folder:
            path = Path(folder) / "archive.csv"
            path.write_bytes(captured)

            def change_file_after_open(*args, **kwargs):
                reading = real_reader(*args, **kwargs)
                _ = reading.fieldnames
                path.write_bytes(captured.replace(b",80,", b",99,"))
                return reading

            with patch("historical.csv.DictReader", side_effect=change_file_after_open):
                games, _, manifest, _ = load_exports([path])

        self.assertEqual(games[0].margin, 10)
        self.assertEqual(manifest[0]["sha256"], sha256(captured).hexdigest())

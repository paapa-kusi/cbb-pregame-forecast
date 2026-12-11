import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


from showcase import build_archive


class ArchiveInputTests(unittest.TestCase):
    def test_non_https_source_is_rejected_without_changing_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            pilot = Path(directory) / "pilot.json"
            destination = Path(directory) / "archive.js"
            report = json.loads(build_archive.PILOT.read_text(encoding="utf-8"))
            report["source"] = "http://example.org/report"
            pilot.write_text(json.dumps(report), encoding="utf-8")
            destination.write_text("original snapshot", encoding="utf-8")
            errors = io.StringIO()
            with patch.multiple(build_archive, PILOT=pilot, DEST=destination), \
                    patch("sys.argv", ["build_archive.py"]), contextlib.redirect_stderr(errors):
                self.assertEqual(build_archive.main(), 1)
            self.assertEqual(errors.getvalue(), "Archive bundle unavailable\n")
            self.assertEqual(destination.read_text(encoding="utf-8"), "original snapshot")



import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import live_witness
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


class WitnessInputTests(unittest.TestCase):
    def test_successful_witness_preserves_output(self):
        revision = "a" * 40
        checkpoint = "b" * 40
        run = {
            "path": live_witness.WORKFLOW, "event": "schedule", "head_branch": "main",
            "run_attempt": 1, "conclusion": "success", "head_sha": revision,
        }
        job = {
            "conclusion": "success", "name": f"Live ledger publication {checkpoint}",
            "completed_at": "2026-12-09T12:00:00Z",
            "html_url": "https://github.com/paapa-kusi/cbb-pregame-forecast/actions/runs/1/job/2",
        }
        output = io.StringIO()
        with patch.object(live_witness, "fetch", side_effect=[run, {"jobs": [job]}]), \
                patch("sys.argv", ["live_witness.py", "1", "--reviewed-sha", revision]), \
                contextlib.redirect_stdout(output):
            self.assertEqual(live_witness.main(), 0)
        self.assertEqual(json.loads(output.getvalue()), {
            "commit": checkpoint, "event": "schedule", "run_id": "1",
            "published_at": job["completed_at"], "url": job["html_url"],
        })

    def test_response_limit_and_redirect_rejection(self):
        with patch("live_witness.HTTPSConnection") as connect:
            connection = connect.return_value
            response = connection.getresponse.return_value.__enter__.return_value
            with patch.object(live_witness, "_MAX_BODY_BYTES", 2):
                response.status = 200
                response.read.return_value = b"{}"
                self.assertEqual(live_witness.fetch("runs/1"), {})
                connect.assert_called_once_with("api.github.com", timeout=15)
                connection.request.assert_called_once_with(
                    "GET", "/repos/paapa-kusi/cbb-pregame-forecast/actions/runs/1",
                    headers={"User-Agent": "pregame-ledger"},
                )
                response.read.assert_called_once_with(3)

                response.read.return_value = b"{} "
                with self.assertRaises(ValueError):
                    live_witness.fetch("runs/1")

                response.read.reset_mock()
                response.status = 302
                with self.assertRaises(ValueError):
                    live_witness.fetch("runs/1")
                response.read.assert_not_called()
                self.assertEqual(connect.call_count, 3)
                self.assertEqual(connection.request.call_count, 3)
                self.assertEqual(connection.close.call_count, 3)

    def test_cli_uses_generic_message_on_malformed_response(self):
        errors = io.StringIO()
        output = io.StringIO()
        with patch.object(live_witness, "fetch", return_value={"path": "unused"}), \
                patch("sys.argv", ["live_witness.py", "1", "--reviewed-sha", "a" * 40]), \
                contextlib.redirect_stderr(errors), contextlib.redirect_stdout(output):
            self.assertEqual(live_witness.main(), 1)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(errors.getvalue(), "Publication witness unavailable\n")

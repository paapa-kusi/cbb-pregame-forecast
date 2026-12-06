"""Command parity against a physical SQLite ledger with synthetic evidence."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from prospective_finals import OfficialCapture, normalize
import prospective_receipt as live
from test_prospective_receipt import fixture


class ForecastCliTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        source = Path(live.__file__).resolve().parent
        for name in ("app.py", "prospective_receipt.py"):
            shutil.copyfile(source / name, self.root / name)
        self.env = os.environ | {"PYTHONPATH": str(source)}
        self.env.pop("PYTHONDONTWRITEBYTECODE", None)
        self.ledger = self.root / "private-data" / live.DB_NAME

    def assert_cli_parity(self, *args, returncode=0):
        def invoke(*command):
            result = subprocess.run([sys.executable, "-B", *command, *args], cwd=self.root,
                                    env=self.env, capture_output=True, timeout=15)
            return result.returncode, result.stdout, result.stderr

        expected = invoke("prospective_receipt.py")
        self.assertEqual(expected[0], returncode, expected)
        actual = invoke("app.py", "forecast")
        self.assertEqual(actual, expected)
        self.assertFalse((self.root / "__pycache__").exists())
        return actual[1]

    def test_forecast_after_option_terminator_reports_usage_error(self):
        for args in ([], ["--help"], ["dry-run", "--approved-capture", "0"]):
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, "-B", "app.py", "--", "forecast", *args],
                                        cwd=self.root, env=self.env, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"put forecast before --", result.stderr)
                self.assertNotIn(b"Traceback", result.stderr)
        self.assertFalse(self.ledger.parent.exists())

    def test_help_and_rejected_options_match_legacy(self):
        self.assertIn(b"--approved-official", self.assert_cli_parity("--help"))
        self.assert_cli_parity("dry-run", "--approved-capture", "0", returncode=1)
        self.assert_cli_parity("settle", "--approved-official", "0", returncode=1)
        self.assertFalse(self.ledger.parent.exists())

    @unittest.skipUnless(os.name == "posix", "POSIX signal exit convention")
    def test_signalled_producer_reports_shell_status(self):
        (self.root / "prospective_receipt.py").write_text(
            "import os, signal\nos.kill(os.getpid(), signal.SIGTERM)\n", encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", "app.py", "forecast", "lock"],
                                cwd=self.root, env=self.env, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 143)

    def test_mutating_commands_forward_once_to_the_producer(self):
        # A stand-in producer records its exact inputs without opening an approved feed.
        (self.root / "fixture_marker.py").write_text("", encoding="utf-8")
        (self.root / "prospective_receipt.py").write_text(
            "import fixture_marker, json, sys\n"
            "from pathlib import Path\n"
            "with Path('calls.jsonl').open('a', encoding='utf-8') as log:\n"
            "    log.write(json.dumps(sys.argv[1:]) + '\\n')\n",
            encoding="utf-8",
        )
        invocations = [
            ["dry-run", "--approved-capture", "2"],
            ["declare", "--approved-capture", "2"],
            ["lock", "--approved-capture", "2"],
            ["settle", "--approved-official", "3"],
        ]
        for args in invocations:
            self.assert_cli_parity(*args)
        calls = (self.root / "calls.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(call) for call in calls],
                         [args for args in invocations for _ in range(2)])

    def test_readback_preserves_frozen_receipts_and_correction_state(self):
        self.ledger.parent.mkdir()
        capture, event = fixture()
        live.register(self.ledger, capture,
                      clock=lambda: datetime(2026, 12, 6, 7, 59, 59, tzinfo=timezone.utc))
        live.record(self.ledger, capture, persist=True,
                    clock=lambda: datetime(2026, 12, 6, 8, tzinfo=timezone.utc))
        registry = {"g": {issuer: {"organization": issuer, "url": f"https://{issuer}.example/results"}
                          for issuer in ("alpha", "beta")}}
        final = dict(game="g", home="a", away="b", neutral=False, division="NCAA-D1",
                     tipoff=event["scheduled_tip_utc"], status="final", home_points=80,
                     away_points=70, recorded_at="2026-12-06T22:00:00Z")
        observed = "2026-12-06T22:01:00Z"
        rows = [normalize(final | {"source": issuer}, registry, observed) for issuer in registry["g"]]
        settled_at = lambda: datetime(2026, 12, 6, 23, tzinfo=timezone.utc)
        live.settle(self.ledger, OfficialCapture(observed, "b" * 64, registry, rows), clock=settled_at)
        before = sha256(self.ledger.read_bytes()).hexdigest()
        scored = json.loads(self.assert_cli_parity("readback"))
        self.assertEqual(scored["counts"]["scored"], 1)
        self.assertEqual(sha256(self.ledger.read_bytes()).hexdigest(), before)

        observed = "2026-12-06T22:03:00Z"
        correction = normalize(final | {"source": "beta", "home_points": 82,
                                        "recorded_at": "2026-12-06T22:02:00Z"}, registry, observed)
        live.settle(self.ledger, OfficialCapture(observed, "c" * 64, registry, [correction]), clock=settled_at)
        before = sha256(self.ledger.read_bytes()).hexdigest()
        pending = json.loads(self.assert_cli_parity("readback"))
        self.assertEqual(pending["pending_reasons"], {"conflicting_finals": 1})
        self.assertEqual(pending["score_receipts"], scored["score_receipts"])
        self.assertNotIn("paired_mae", pending)
        self.assertEqual(sha256(self.ledger.read_bytes()).hexdigest(), before)

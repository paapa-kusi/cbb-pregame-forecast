import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase


ROOT = Path(__file__).resolve().parents[1]


class PublicErrorsTest(TestCase):
    def test_input_paths_do_not_appear_in_runtime_diagnostics(self):
        with TemporaryDirectory() as temp:
            path = str(Path(temp) / "local-evidence-marker.json")
            cases = (
                ("app.py", "field", "--capture", path),
                ("app.py", "observed", "--db", path, "--game", "g", "--before", "2026-12-09T00:00:00Z"),
                ("market_eval.py", path),
            )
            for args in cases:
                with self.subTest(cli=args[0]):
                    run = subprocess.run([sys.executable, "-B", *args], cwd=ROOT, capture_output=True)
                    self.assertEqual(run.returncode, 2)
                    self.assertEqual(run.stdout, b"")
                    self.assertNotIn(b"local-evidence-marker", run.stderr)
                    self.assertNotIn(b"Traceback", run.stderr)

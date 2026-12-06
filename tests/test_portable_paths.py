"""Synthetic (labeled fixture) checks that operator paths replace machine-specific defaults."""

from hashlib import sha256
from importlib import reload
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import prospective_receipt as live
import results_pass_audit as audit

ROOT = Path(live.__file__).resolve().parent
HEADER = ("Id,StartDate,Status,HomeTeamId,AwayTeamId,HomePoints,AwayPoints,NeutralSite,"
          "StartTimeTbd,HomeConference,AwayConference,HomeTeam,AwayTeam,SeasonType\n")
ROW = "1,2026-12-07T20:00:00Z,scheduled,10,20,0,0,false,false,X,Y,Synthetic A,Synthetic B,regular\n"
STAMP = "2026-12-06T07:00:00Z"


class PortablePathTests(unittest.TestCase):
    def test_sources_have_no_machine_specific_absolute_paths(self):
        for name in ("prospective_receipt.py", "results_pass_audit.py"):
            self.assertIsNone(re.search(r"/(?:Users|home)/", (ROOT / name).read_text()), name)

    def test_defaults_stay_inside_the_checkout(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(live.capture_dir(), ROOT / "private-data")

    def test_audit_default_data_dir_is_local(self):
        self.addCleanup(reload, audit)
        with patch.dict(os.environ, {"CBB_PRIVATE_DATA": "caller-selected"}):
            try:
                with patch.dict(os.environ, {}, clear=True):
                    self.assertEqual(reload(audit).DATA, ROOT / "private-data")
                with patch.dict(os.environ, {"CBB_PRIVATE_DATA": "operator-selected"}):
                    self.assertEqual(reload(audit).DATA, Path("operator-selected"))
            finally:
                reload(audit)
            self.assertEqual(os.environ["CBB_PRIVATE_DATA"], "caller-selected")
            self.assertEqual(audit.DATA, Path("caller-selected"))

    def test_capture_dir_precedence_and_digest_gate(self):
        with TemporaryDirectory() as env_dir, TemporaryDirectory() as flag_dir:
            body = (HEADER + ROW).encode()
            for directory in (env_dir, flag_dir):
                (Path(directory) / "c.csv").write_bytes(body)
            digest = sha256(body).hexdigest()
            with patch.dict("os.environ", {"CBB_CAPTURE_DIR": env_dir}):
                self.assertEqual(live.capture_dir(), Path(env_dir))
                self.assertEqual(live.capture_dir(flag_dir), Path(flag_dir))
                capture = live.load_capture(Path("c.csv"), STAMP, digest)
                self.assertEqual((capture.observed_at, capture.sha256, capture.row_count), (STAMP, digest, 1))
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    live.load_capture(Path("c.csv"), STAMP, "0" * 64, directory=flag_dir)
                with self.assertRaises(ValueError):
                    live.load_capture(Path("c.csv"), "2026-12-06 07:00", digest)
                with self.assertRaisesRegex(ValueError, "bare file name"):
                    live.load_capture(Path("../c.csv"), STAMP, digest)
            with self.assertRaises(OSError):  # nothing is read from an unconfigured location
                live.load_capture(Path("c.csv"), STAMP, digest, directory=ROOT / "no-such-dir")

    def test_registered_capture_is_a_bare_name(self):
        for path, _, _ in live.APPROVED:
            self.assertEqual(path.name, str(path))


if __name__ == "__main__":
    unittest.main()

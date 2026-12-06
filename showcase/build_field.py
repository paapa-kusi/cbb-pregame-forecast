"""Export the independently validated source snapshot and paired metrics for offline display."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, help="alternative normalized local source capture")
    parser.add_argument("--check", action="store_true", help="test the browser artifact for reproducibility")
    args = parser.parse_args()
    extra = ["--capture", str(args.capture.resolve())] if args.capture else []
    reports = {
        cmd: json.loads(subprocess.check_output([sys.executable, "-B", "app.py", cmd, *extra], cwd=ROOT))
        for cmd in ("field", "backtest")
    }
    encoded = json.dumps(reports, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    out = "// Generated with python3 showcase/build_field.py.\nwindow.FIELD_NOTES = " + encoded + ";\n"
    output = HERE / "field-data.js"
    if args.check:
        if not output.is_file() or output.read_text(encoding="utf-8") != out:
            print("Field notes are stale; rebuild with the intended source capture.", file=sys.stderr)
            return 1
    else:
        output.write_text(out, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

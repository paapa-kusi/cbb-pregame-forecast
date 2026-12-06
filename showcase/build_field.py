"""Export the independently validated source snapshot and paired metrics for offline display."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from showcase.build import HERE, cli_json, write_or_check_snapshot  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, help="alternative normalized local source capture")
    parser.add_argument("--check", action="store_true", help="test the browser artifact for reproducibility")
    args = parser.parse_args()
    extra = ["--capture", str(args.capture.resolve())] if args.capture else []
    reports = {cmd: cli_json(cmd, *extra) for cmd in ("field", "backtest")}
    encoded = json.dumps(reports, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    out = "// Generated with python3 showcase/build_field.py.\nwindow.FIELD_NOTES = " + encoded + ";\n"
    return write_or_check_snapshot(
        HERE / "field-data.js", out, check=args.check,
        stale="Field notes are stale; rebuild with the intended source capture.",
    )


if __name__ == "__main__":
    raise SystemExit(main())

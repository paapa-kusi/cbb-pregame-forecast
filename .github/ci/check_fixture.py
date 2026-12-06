"""Verify the labeled synthetic source-selection evaluation through the CLI."""

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = {
    "cutoff": "2025-03-20T19:15:00Z",
    "date_only_latest": {"correct": 2, "total": 4},
    "fixture": "synthetic",
    "metric": "exact source-ID match per labeled team-game, including abstention",
    "point_in_time": {"correct": 4, "total": 4},
}


def main() -> int:
    output = subprocess.check_output([sys.executable, "-B", "app.py", "compare"], cwd=ROOT)
    actual = json.loads(output)
    if actual != EXPECTED:
        print("Synthetic fixture evaluation changed.", file=sys.stderr)
        print(f"Expected: {json.dumps(EXPECTED, sort_keys=True)}", file=sys.stderr)
        print(f"Actual:   {json.dumps(actual, sort_keys=True)}", file=sys.stderr)
        return 1
    print("Synthetic fixture source selection: point-in-time 4/4, date-only 2/4.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

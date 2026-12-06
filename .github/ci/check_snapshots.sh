#!/usr/bin/env bash
set -euo pipefail

# The replay and Field Notes builders exist on both supported baselines.
python3 -B showcase/build.py --check
python3 -B showcase/build_field.py --check
for entry in build_archive.py:archive-data.js build_scouting_story.py:scouting-story-data.js; do
  builder="showcase/${entry%%:*}"
  snapshot="showcase/${entry#*:}"
  if [[ -f "$builder" ]]; then
    python3 -B "$builder" --check
  elif [[ -f "$snapshot" ]]; then
    printf 'Missing builder %s for %s\n' "$builder" "$snapshot" >&2
    exit 1
  else
    printf 'Snapshot builder absent in this checkout: %s\n' "$builder"
  fi
done

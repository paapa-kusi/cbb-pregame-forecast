"""Fetch the public GitHub-server timestamp for one scheduled ledger checkpoint."""
import argparse
from http.client import HTTPException, HTTPSConnection
import json
import re
import sys

_HOST = "api.github.com"
_ACTIONS_PATH = "/repos/paapa-kusi/cbb-pregame-forecast/actions"
_MAX_BODY_BYTES = 1024 * 1024
WORKFLOW = ".github/workflows/live-ledger.yml"


def fetch(path):
    connection = HTTPSConnection(_HOST, timeout=15)
    try:
        connection.request("GET", f"{_ACTIONS_PATH}/{path}", headers={"User-Agent": "pregame-ledger"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise ValueError("unexpected GitHub Actions API status")
            body = response.read(_MAX_BODY_BYTES + 1)
    finally:
        connection.close()
    if len(body) > _MAX_BODY_BYTES:
        raise ValueError("GitHub Actions API response exceeded size limit")
    return json.loads(body)


def verify_run(run, reviewed_sha):
    return (run["path"], run["event"], run["head_branch"], run["run_attempt"],
            run["conclusion"], run["head_sha"]) == (
                WORKFLOW, "schedule", "main", 1, "success", reviewed_sha)


def witness(run_id, reviewed_sha):
    run = fetch(f"runs/{run_id}")
    if not verify_run(run, reviewed_sha):
        raise ValueError("expected a successful original schedule run of the reviewed revision")
    jobs = fetch(f"runs/{run_id}/attempts/1/jobs")["jobs"]
    candidates = [job for job in jobs if job["conclusion"] == "success"
                  and job["name"].startswith("Live ledger publication ")]
    if len(candidates) != 1:
        raise ValueError("expected one successful publication witness")
    job = candidates[0]
    commit = job["name"].removeprefix("Live ledger publication ")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("publication witness missing the exact checkpoint SHA")
    return {"commit": commit, "event": "schedule", "run_id": str(run_id),
            "published_at": job["completed_at"], "url": job["html_url"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", type=int)
    parser.add_argument("--reviewed-sha", required=True)
    args = parser.parse_args()
    if args.run_id < 1 or not re.fullmatch(r"[0-9a-f]{40}", args.reviewed_sha):
        parser.error("a positive run ID and full reviewed revision SHA are required")
    try:
        print(json.dumps(witness(args.run_id, args.reviewed_sha), sort_keys=True))
    except (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        print("Publication witness unavailable", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Scouting replays, public schedule evidence, and retrospective evaluation."""

import argparse
from contextlib import closing
import json
import sqlite3
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Sequence

from field import DATA, backtest, field_report, load_capture
from historical import report as historical_report
from forecasts import issue, open_forecasts, paired, settle
from observations import Archive, day, ingest_jsonl, open_ledger, replay
import cohort

from briefing import FORM_LIMIT, TEAMS, TIPOFF_TEXT, compare, fixture_store, parse_utc, team_brief, utc_text


def main(argv: Sequence[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "forecast":
        # Let the audited CLI own parsing, capture approval, and receipt provenance.
        script = Path(__file__).resolve().with_name("prospective_receipt.py")
        status = subprocess.run([sys.executable, "-B", str(script), *argv[1:]]).returncode
        return status if status >= 0 else 128 - status

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add_ledger_command(
        name: str, help_text: str, *, game: bool = False, db_help: str | None = None
    ) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--db", required=True, type=Path, help=db_help)
        if game:
            command.add_argument("--game", required=True)
        return command

    commands.add_parser("forecast", help="operate the approved prospective forecast ledger")
    brief = commands.add_parser("brief", help="show the pregame evidence and team summaries")
    brief.add_argument("--before", default=TIPOFF_TEXT, help="exclusive UTC evidence cutoff")
    commands.add_parser("compare", help="score source selection on labeled synthetic examples")
    field_commands = {
        "field": commands.add_parser("field", help="show the public-source snapshot and scheduled matchups"),
        "backtest": commands.add_parser("backtest", help="compare date-ordered margins on real final scores"),
    }
    for command in field_commands.values():
        command.add_argument("--capture", type=Path, default=DATA, help="validated local source capture JSON")
    archive = commands.add_parser("archive", help="reconstruct Clemson–Syracuse from dated official publications")
    archive.add_argument("--before-day-et", required=True, help="exclusive date, YYYY-MM-DD")
    capture = add_ledger_command("capture", "append a private, normalized prospective batch")
    capture.add_argument("--jsonl", required=True, type=Path)
    capture.add_argument("--observed-at", help="canonical UTC actual retrieval time; default now")
    observed = add_ledger_command("observed", "read a strict as-observed cutoff from the prospective ledger", game=True)
    observed.add_argument("--before", required=True)
    historical = commands.add_parser("historical", help="compare baselines on private CBBD game exports")
    historical.add_argument("--csv", required=True, action="append", type=Path)
    historical.add_argument("--test-from", required=True, help="earliest scored UTC date, YYYY-MM-DD")
    forecast = add_ledger_command("issue", "freeze candidate and baseline margins from current pre-tip evidence", game=True)
    add_ledger_command("settle", "adjudicate a previously issued forecast against observed finals", game=True)
    add_ledger_command("paired", "show paired prospective scores and coverage")
    forecast.add_argument("--model-id", required=True)
    forecast.add_argument("--candidate", required=True, type=float, help="candidate predicted home-minus-away margin")
    forecast.add_argument("--home-edge", required=True, type=float, help="baseline predicted home-minus-away margin")
    cohort_commands = {}
    for name in ("declare", "capture", "lock", "settle", "report", "demo"):
        cohort_commands[name] = add_ledger_command(
            "cohort-" + name, "predeclared paired cohort: " + name, game=name in {"lock", "settle"},
            db_help="separate cohort database, never the issued pilot ledger")
    cohort_commands["declare"].add_argument("--json", required=True, type=Path)
    cohort_commands["capture"].add_argument("--capture", required=True, type=Path, help="local JSONL evidence")
    cohort_commands["report"].add_argument("--before", help="read-only exclusive UTC evidence cutoff; never changes write clocks")
    if list(argv[:2]) == ["--", "forecast"]:
        parser.error("put forecast before --")
    args = parser.parse_args(argv)
    if args.command.startswith("cohort-"):
        operation = args.command.removeprefix("cohort-")
        try:
            with closing(cohort.open_cohort(args.db, read_only=operation == "report")) as ledger:
                if operation == "declare":
                    report = cohort.declare(ledger, json.loads(args.json.read_text(encoding="utf-8")))
                elif operation == "capture":
                    rows = [json.loads(line) for line in args.capture.read_text(encoding="utf-8").splitlines() if line.strip()]
                    report = cohort.capture(ledger, rows)
                elif operation == "lock":
                    report = cohort.lock(ledger, args.game)
                elif operation == "settle":
                    report = cohort.settle(ledger, args.game)
                elif operation == "demo":
                    report = cohort.demo(ledger)
                else:
                    cutoff = cohort.stamp(args.before) if args.before else None
                    report = cohort.report(ledger, clock=(lambda: cutoff) if cutoff else None)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, sqlite3.Error):
            parser.error("invalid or unavailable cohort input")
    elif args.command in {"archive", "capture", "observed", "historical", "issue", "settle", "paired"}:
        try:
            if args.command == "archive":
                report = Archive.load().before(args.before_day_et)
            elif args.command == "capture":
                report = ingest_jsonl(args.db, args.jsonl, args.observed_at)
            elif args.command == "observed":
                with closing(open_ledger(args.db, read_only=True)) as ledger:
                    report = replay(ledger, args.game, args.before)
            elif args.command == "historical":
                report = historical_report(args.csv, day(args.test_from))
            else:
                with closing(open_forecasts(args.db, read_only=args.command == "paired")) as ledger:
                    if args.command == "issue":
                        report = issue(ledger, args.game, args.candidate, args.home_edge, args.model_id)
                    elif args.command == "settle":
                        report = settle(ledger, args.game)
                    else:
                        report = paired(ledger)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, sqlite3.Error):
            parser.error("invalid or unavailable evidence or ledger")
    elif args.command == "compare":
        report = compare()
    elif args.command in {"field", "backtest"}:
        engine = field_report if args.command == "field" else backtest
        try:
            report = engine(load_capture(args.capture))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            field_commands[args.command].error("invalid source capture")
    else:
        try:
            cutoff = parse_utc(args.before)
        except ValueError:
            brief.error("cutoff must be a UTC timestamp")
        if cutoff > parse_utc(TIPOFF_TEXT):
            brief.error("cutoff must be at or before scheduled tipoff")
        with fixture_store() as store:
            report = {
                "fixture": "synthetic",
                "matchup": "McNeese vs Clemson",
                "scheduled_tipoff": TIPOFF_TEXT,
                "cutoff": utc_text(cutoff),
                "form_limit": FORM_LIMIT,
                "teams": [asdict(team_brief(store, team, cutoff)) for team in TEAMS],
            }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

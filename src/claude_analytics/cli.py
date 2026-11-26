"""The command line: `collect` makes a run and its report; `report` builds the latest run's again.

Progress and diagnostics go to standard error, the run's folder to standard output. The status
is 1 when a transcript could not be read, 2 when the command, its options, the data directory
or its lock refuse the run.
"""

import argparse
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from claude_analytics import run, store


def main(argv: list[str] | None = None) -> int:
    """Run the command that the arguments name, and return its status."""
    parser = argparse.ArgumentParser(
        prog="claude-analytics", description="Where Claude Code's tokens went."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("collect", help="read the transcripts into a new run")
    collect.add_argument("--claude-dir", help="Claude Code's directory, else $CLAUDE_CONFIG_DIR")
    collect.add_argument("--settle", type=float, default=10, metavar="MINUTES")
    report = commands.add_parser("report", help="build the latest run's report again")
    for command in (collect, report):
        command.add_argument("--data-dir", help="where runs go, else $CLAUDE_ANALYTICS_DATA_DIR")
        command.add_argument("--tz", metavar="ZONE", help="the time zone of days and hours")
        command.add_argument(
            "--billing-day",
            type=int,
            metavar="DAY",
            help="the day of the month a billing period begins, else $CLAUDE_ANALYTICS_BILLING_DAY",
        )
    arguments = parser.parse_args(argv)
    try:
        if arguments.tz:
            ZoneInfo(arguments.tz)
        periods = store.Periods(arguments.tz, store.billing_day(arguments.billing_day))
        data = store.data_dir(arguments.data_dir)
        if arguments.command == "report":
            sys.stdout.write(f"{run.rebuild(data, periods=periods)}\n")
            return 0
        claude = Path(
            arguments.claude_dir or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
        )
        if not (claude / "projects").is_dir():
            message = f"no projects folder in {claude}"
            raise NotADirectoryError(message)
        folder, manifest = run.collect(claude, data, settle=arguments.settle * 60, periods=periods)
    except (OSError, ValueError, ZoneInfoNotFoundError) as error:
        sys.stderr.write(f"claude-analytics: {error}\n")
        return 2
    entries = manifest["transcripts"].items()
    failed = {path: entry["error"] for path, entry in entries if entry["status"] == "failed"}
    for path, error in failed.items():
        sys.stderr.write(f"claude-analytics: {path}: {error}\n")
    added = ", ".join(f"{table} {rows}" for table, rows in manifest["added"].items())
    sys.stderr.write(f"read {len(manifest['transcripts'])} transcripts, added {added}\n")
    sys.stdout.write(f"{folder}\n")
    return 1 if failed else 0

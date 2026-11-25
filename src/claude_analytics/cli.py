"""The command line: `collect` makes a run of the transcripts and its report.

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
    parser = argparse.ArgumentParser(prog="claude-analytics", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("collect", help="read the transcripts into a new run")
    collect.add_argument("--claude-dir", help="Claude Code's directory, else $CLAUDE_CONFIG_DIR")
    collect.add_argument("--data-dir", help="where runs go, else $CLAUDE_ANALYTICS_DATA_DIR")
    collect.add_argument("--settle", type=float, default=10, metavar="MINUTES")
    collect.add_argument("--tz", metavar="ZONE", help="the time zone of days and hours")
    arguments = parser.parse_args(argv)
    claude = arguments.claude_dir or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    try:
        if arguments.tz:
            ZoneInfo(arguments.tz)
        if not (Path(claude) / "projects").is_dir():
            message = f"no projects folder in {claude}"
            raise NotADirectoryError(message)
        folder, manifest = run.collect(
            Path(claude),
            store.data_dir(arguments.data_dir),
            settle=arguments.settle * 60,
            zone=arguments.tz,
        )
    except (OSError, ValueError, ZoneInfoNotFoundError) as error:
        sys.stderr.write(f"claude-analytics: {error}\n")
        return 2
    failed = {
        path: entry
        for path, entry in manifest["transcripts"].items()
        if entry["status"] == "failed"
    }
    for path, entry in failed.items():
        sys.stderr.write(f"claude-analytics: {path}: {entry['error']}\n")
    added = ", ".join(f"{table} {rows}" for table, rows in manifest["added"].items())
    sys.stderr.write(f"read {len(manifest['transcripts'])} transcripts, added {added}\n")
    sys.stdout.write(f"{folder}\n")
    return 1 if failed else 0

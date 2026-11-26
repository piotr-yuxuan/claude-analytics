"""The store: the facts of a data directory's runs, and the views of views.sql over them.

The report and the notebook read the store through these views alone.
"""

import json
import os
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING

import duckdb
import pyarrow as pa

from claude_analytics.context_window import context_windows
from claude_analytics.price import price_list
from claude_analytics.transcript import SCHEMAS, SINCE

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

MANIFEST, PARTIAL = "manifest.json", ".partial"
# Each table as a run writes it: its facts, with the run's id and the transcript's path.
STORED = {
    table: schema.append(pa.field("run", pa.string())).append(pa.field("path", pa.string()))
    for table, schema in SCHEMAS.items()
}
DIMENSIONS = (
    *("project", "cwd", "thread_kind", "agent_type", "workflow_phase", "model", "effort"),
    *("speed", "skill", "plugin", "language", "hour", "weekday", "version", "entrypoint"),
    "git_branch",
)
# The session measures that a range keeps requests by, and the requests' own.
MEASURES = ("spend", "requests", "duration_minutes", "largest_input_total")
LEVELS = ("day", "fill", "five_hour_share", "seven_day_share")
# What a breakdown sums for each group: spend is at least its sum, lacking the unpriced requests.
SUMS = (
    "count(*) as requests, sum(input_total) as input_tokens, "
    "sum(coalesce(output_tokens, 0)) as output_tokens, sum(spend) as spend, "
    "count(*) filter (not priced) as unpriced, count(*) filter (not output_known) as unknown, "
    "sum(active_seconds) / 3600 as active_hours, count(distinct session) as sessions"
)


def data_dir(option: str | None = None) -> Path:
    """Choose the data directory: the option, else $CLAUDE_ANALYTICS_DATA_DIR, else XDG's."""
    chosen = option or os.environ.get("CLAUDE_ANALYTICS_DATA_DIR")
    if chosen:
        return Path(chosen)
    share = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(share) / "claude-analytics"


def run_folders(data: Path) -> list[Path]:
    """List the folders of a data directory's runs that hold a manifest, oldest first."""
    manifests = (data / "runs").glob(f"*/{MANIFEST}")
    return sorted(path.parent for path in manifests if not path.parent.name.endswith(PARTIAL))


def connect(
    data: Path,
    *,
    making: Path | None = None,
    zone: str | None = None,
    billing_day: int | None = None,
) -> duckdb.DuckDBPyConnection:
    """Open the store of a data directory, with the folder of a run being made if one is.

    Times are cut into days and hours in the time zone `zone`, else the machine's, and billing
    periods begin on the day `billing_day` of a month, none without it. A table is read from the
    folders whose facts version has it, and is empty if none does. The table `transcripts` gives
    the status of each transcript in the latest run's manifest.
    """
    folders = [*run_folders(data), *([making] if making else [])]
    if not folders:
        message = f"no run in {data / 'runs'}"
        raise FileNotFoundError(message)
    connection = duckdb.connect()
    if zone:
        connection.execute("set TimeZone = ?", [zone])
    connection.execute("set variable billing_day = ?", [billing_day])
    manifests = [json.loads((folder / MANIFEST).read_text("utf-8")) for folder in folders]
    for table, schema in STORED.items():
        files = [
            str(folder / f"{table}.parquet")
            for folder, manifest in zip(folders, manifests, strict=True)
            if manifest["facts_version"] >= SINCE.get(table, 1)
        ]
        if files:
            connection.read_parquet(files, union_by_name=True).create_view(f"facts_{table}")
        else:
            connection.register(f"facts_{table}", schema.empty_table())
    prices = pa.Table.from_pylist([price._asdict() for price in price_list()])
    connection.register("prices", prices)
    windows = pa.Table.from_pylist([window._asdict() for window in context_windows()])
    connection.register("context_windows", windows)
    latest = manifests[-1]["transcripts"]
    statuses = [
        {"path": path, "status": entry["status"], "error": entry.get("error")}
        for path, entry in latest.items()
    ]
    columns = pa.schema([("path", pa.string()), ("status", pa.string()), ("error", pa.string())])
    connection.register("transcripts", pa.Table.from_pylist(statuses, columns))
    connection.execute(resources.files(__package__).joinpath("views.sql").read_text("utf-8"))
    return connection


def breakdown(
    connection: duckdb.DuckDBPyConnection,
    dimension: str,
    *,
    grain: str | None = None,
    where: Mapping[str, Collection[object]] | None = None,
    ranges: Mapping[str, tuple[object, object]] | None = None,
) -> duckdb.DuckDBPyRelation:
    """Sum requests, tokens and spend by a dimension, and by day or week when a grain is given.

    `where` keeps the requests that have one of the values it gives, `ranges` those whose day,
    fill or estimated share, or whose session's measure, is within its bounds, inclusive; a bound
    of None is open.
    """
    where, ranges = dict(where or {}), dict(ranges or {})
    known = {dimension, *where} <= set(DIMENSIONS) and set(ranges) <= {*MEASURES, *LEVELS}
    if not known or grain not in {None, "day", "week"}:
        message = f"unknown dimension, grain or measure in {dimension}, {grain}, {where}, {ranges}"
        raise ValueError(message)
    kept = {"requests": connection.view("requests"), "sessions": connection.view("sessions")}
    column, constant = duckdb.ColumnExpression, duckdb.ConstantExpression
    conditions = [
        ("requests", column(name).isin(*map(constant, values))) for name, values in where.items()
    ]
    for name, (low, high) in ranges.items():
        table = "requests" if name in LEVELS else "sessions"
        conditions += [(table, column(name) >= constant(low))] if low is not None else []
        conditions += [(table, column(name) <= constant(high))] if high is not None else []
    for table, condition in conditions:
        kept[table] = kept[table].filter(condition)
    groups = ", ".join(name for name in (grain, dimension) if name)
    sessions = kept["sessions"].select("session")
    requests = kept["requests"].join(sessions, "session", how="semi")
    return requests.aggregate(f"{groups}, {SUMS}", groups)

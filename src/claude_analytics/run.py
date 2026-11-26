"""Runs: each reads what the transcripts hold past the last run's watermarks into a new folder.

A run holds the data directory's lock, writes its folder under a temporary name and renames it
once complete; it changes no other run's folder.
"""

import fcntl
import hashlib
import json
import shutil
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import TYPE_CHECKING, NamedTuple

import pyarrow as pa
import pyarrow.parquet as pq

from claude_analytics import report, store, transcript
from claude_analytics.store import MANIFEST, PARTIAL, run_folders

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

# The version of the facts that the code writes: a run of another version reads all again.
FACTS_VERSION = 2
FINGERPRINT = 4096
REPORT = "report.html"


class Watermark(NamedTuple):
    """Where a run began and stopped reading a transcript, its size, and its first bytes' hash."""

    start: int
    stop: int
    size: int
    fingerprint: str


@contextmanager
def locked(data: Path) -> Iterator[None]:
    """Hold the data directory's lock; raise BlockingIOError while another holds it."""
    data.mkdir(parents=True, exist_ok=True)
    with (data / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def read(path: Path, mark: dict | None, *, idle: float, now: float) -> tuple[dict, dict]:
    """Read a transcript's settled lines past its watermark into its manifest entry and its rows.

    The file is idle when unmodified for `idle` seconds before `now`. A transcript shorter than
    its watermark's stop, or whose first bytes changed, is read again from its start; one that
    cannot be read keeps its watermark, with the status `failed` and its error.
    """
    try:
        status = path.stat()
        with path.open("rb") as file:
            head = file.read(FINGERPRINT)
            stop = (mark or {}).get("stop", 0)
            same = hashlib.sha256(head[:stop]).hexdigest() == (mark or {}).get("fingerprint")
            start = stop if same and status.st_size >= stop else 0
            file.seek(start)
            chunk = file.read(max(status.st_size - start, 0))
        end = start + transcript.settled_end(chunk, idle=now - status.st_mtime >= idle)
        rows = transcript.facts(path, chunk[: end - start], start)
    except (OSError, ValueError) as error:
        return (mark or {}) | {"status": "failed", "error": str(error)}, {}
    watermark = Watermark(start, end, status.st_size, hashlib.sha256(head[:end]).hexdigest())
    return watermark._asdict() | {"status": "read" if end > start else "unchanged"}, rows


def collect(
    claude: Path,
    data: Path,
    *,
    settle: float,
    periods: store.Periods | None = None,
    now: datetime | None = None,
) -> tuple[Path, dict]:
    """Make a run of a Claude directory's transcripts in a data directory: its folder, manifest.

    A transcript is idle once unmodified for `settle` seconds. Raise OSError when the lock is
    held or a folder of the run's id exists; a transcript that cannot be read fails its own row.
    The report cuts time into the periods given.
    """
    began, (zone, day) = now or datetime.now(UTC), periods or store.Periods()
    with locked(data):
        for folder in (data / "runs").glob("*/"):
            if folder.name.endswith(PARTIAL) or not (folder / MANIFEST).exists():
                shutil.rmtree(folder)
        folder = data / "runs" / began.strftime("%Y%m%dT%H%M%SZ")
        if folder.exists():
            message = f"a run of this second exists: {folder}"
            raise FileExistsError(message)
        partial = folder.with_name(folder.name + PARTIAL)
        partial.mkdir(parents=True)
        latest = [json.loads((run / MANIFEST).read_text("utf-8")) for run in run_folders(data)[-1:]]
        previous = latest[0] if latest else {}
        marks = previous["transcripts"] if previous.get("facts_version") == FACTS_VERSION else {}
        entries = {path: mark | {"status": "gone"} for path, mark in marks.items()}
        tables: dict[str, list[dict]] = {table: [] for table in transcript.SCHEMAS}
        for path in sorted({path for glob in transcript.PATTERNS for path in claude.glob(glob)}):
            relative = path.relative_to(claude).as_posix()
            entries[relative], rows = read(
                path, marks.get(relative), idle=settle, now=began.timestamp()
            )
            for table, table_rows in rows.items():
                tables[table] += [
                    row | {"run": folder.name, "path": relative} for row in table_rows
                ]
        for table, schema in store.STORED.items():
            rows = pa.Table.from_pylist(tables[table], schema)
            pq.write_table(rows, partial / f"{table}.parquet")
        manifest = {
            "id": folder.name,
            "start": began.isoformat(),
            "end": datetime.now(UTC).isoformat(),
            "options": {
                "claude_dir": str(claude),
                "settle_seconds": settle,
                "tz": zone,
                "billing_day": day,
            },
            "facts_version": FACTS_VERSION,
            "transcripts": entries,
            "added": {table: len(rows) for table, rows in tables.items()},
        }
        (partial / MANIFEST).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        with store.connect(data, making=partial, periods=periods) as connection:
            (partial / REPORT).write_text(report.render(connection), encoding="utf-8")
        partial.rename(folder)
    return folder, manifest


def rebuild(data: Path, *, periods: store.Periods | None = None) -> Path:
    """Build the latest run's report again from the whole store, as after a change of the code."""
    if not run_folders(data):
        message = f"no run in {data / 'runs'}"
        raise FileNotFoundError(message)
    with locked(data), store.connect(data, periods=periods) as connection:
        latest = run_folders(data)[-1]
        (latest / REPORT).write_text(report.render(connection), encoding="utf-8")
    return latest

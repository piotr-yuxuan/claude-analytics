"""The scenarios of docs/concepts.md about runs: watermarks, settled lines, the lock, folders."""

import json
import os
import time
from typing import TYPE_CHECKING

from claude_analytics import run, store
from claude_analytics.cli import main
from tests.claude import assistant, collect, lines, refusal, write

if TYPE_CHECKING:
    from pathlib import Path

KEY = "projects/-r-app/s.jsonl"
# Fourteen lines, the tenth an api-request line.
FOURTEEN = [assistant(f"m{i}", at=f"10:0{i}") for i in range(9)]
FOURTEEN += [{"type": "api-request", "id": "r1"}]
FOURTEEN += [assistant(f"n{i}", at=f"10:2{i}") for i in range(4)]


def requests(data: Path) -> list[tuple]:
    """Give the message id and count of each request that the store of a data directory holds."""
    query = "select message_id, count(*) from requests group by all order by all"
    return store.connect(data).sql(query).fetchall()


def catch_up(tmp_path: Path) -> tuple[dict, dict, Path]:
    """Run A reads three settled lines; two lines are appended; run B reads the transcript.

    The three lines pass 4,096 bytes, the longest start of a file that a fingerprint hashes.
    """
    claude, data = tmp_path / "claude", tmp_path / "data"
    lines_a = [assistant(f"m{i}", at=f"10:0{i}", pad="x" * 1_500) for i in range(3)]
    path = write(claude, "-r-app/s.jsonl", *lines_a)
    first = collect(claude, data)["transcripts"][KEY]
    with path.open("a", encoding="utf-8") as file:
        file.write(lines(assistant("m3", at="10:03"), assistant("m4", at="10:04")))
    return first, collect(claude, data, later=1)["transcripts"][KEY], path


def test_run_catch_up(tmp_path: Path) -> None:
    """Run B reads from A's stop to the new end, and the store counts five facts, each once."""
    first, second, path = catch_up(tmp_path)
    assert (second["start"], second["stop"]) == (first["stop"], path.stat().st_size)
    assert requests(tmp_path / "data") == [(f"m{i}", 1) for i in range(5)]


def test_run_read_twice(tmp_path: Path) -> None:
    """Rejected: run B's watermark for that transcript beginning at 0."""
    assert catch_up(tmp_path)[1]["start"] != 0


def tail(tmp_path: Path, age: float) -> tuple[dict, Path]:
    """Read the fourteen lines, last modified `age` seconds ago, with a settle period of 10 min."""
    path = write(tmp_path / "claude", "-r-app/s.jsonl", *FOURTEEN)
    os.utime(path, (time.time() - age, time.time() - age))
    return collect(tmp_path / "claude", tmp_path / "data", settle=600)["transcripts"][KEY], path


def test_run_unsettled_tail(tmp_path: Path) -> None:
    """Modified a minute ago, its 10th line of 14 the last api-request: it stops after line 10."""
    mark, path = tail(tmp_path, 60)
    ten = len("".join(path.read_text("utf-8").splitlines(keepends=True)[:10]).encode())
    assert (mark["start"], mark["stop"], len(requests(tmp_path / "data"))) == (0, ten, 9)


def test_run_idle_tail(tmp_path: Path) -> None:
    """The same transcript unmodified for longer than the settle period: its 14 lines are read."""
    mark, path = tail(tmp_path, 660)
    assert (mark["stop"], len(requests(tmp_path / "data"))) == (path.stat().st_size, 13)


def test_run_small_append(tmp_path: Path) -> None:
    """A transcript of 300 bytes read by run A, then a line appended: run B begins at offset 300."""
    claude, data = tmp_path / "claude", tmp_path / "data"
    record = {"type": "assistant", "sessionId": "s", "message": {"id": "m1"}, "pad": ""}
    path = write(claude, "-r-app/s.jsonl", record | {"pad": "x" * (300 - len(lines(record)))})
    size = path.stat().st_size
    collect(claude, data)
    with path.open("a", encoding="utf-8") as file:
        file.write(lines(assistant("m2", at="10:01")))
    assert (size, collect(claude, data, later=1)["transcripts"][KEY]["start"]) == (300, 300)


def test_run_rewritten(tmp_path: Path) -> None:
    """First bytes changed since run A: run B reads it from 0; the store counts each fact once."""
    claude, data = tmp_path / "claude", tmp_path / "data"
    write(claude, "-r-app/s.jsonl", assistant("m1"), assistant("m2"))
    collect(claude, data)
    write(claude, "-r-app/s.jsonl", assistant("m1", at="10:01"), assistant("m2"), assistant("m3"))
    assert collect(claude, data, later=1)["transcripts"][KEY]["start"] == 0
    assert requests(data) == [("m1", 1), ("m2", 1), ("m3", 1)]


def test_run_gone(tmp_path: Path) -> None:
    """A transcript deleted after run A: its facts stay, and run B's manifest names it as gone."""
    claude, data = tmp_path / "claude", tmp_path / "data"
    path = write(claude, "-r-app/s.jsonl", assistant("m1"))
    collect(claude, data)
    path.unlink()
    assert collect(claude, data, later=1)["transcripts"][KEY]["status"] == "gone"
    assert requests(data) == [("m1", 1)]


def test_run_tolerant(tmp_path: Path) -> None:
    """A transcript that cannot be read fails its own row, the others are read; status 1.

    The report counts it among the transcripts unread.
    """
    claude, data = tmp_path / "claude", tmp_path / "data"
    write(claude, "-r-app/s.jsonl", assistant("m1"))
    (claude / "projects" / "-r-app" / "t.jsonl").write_text('{"type":"user",\n', encoding="utf-8")
    status = main(
        ["collect", "--claude-dir", str(claude), "--data-dir", str(data), "--settle", "0"]
    )
    [manifest] = [json.loads(path.read_text("utf-8")) for path in data.glob("runs/*/manifest.json")]
    statuses = {path: entry["status"] for path, entry in manifest["transcripts"].items()}
    [page] = [path.read_text("utf-8") for path in data.glob("runs/*/report.html")]
    unread = 'id="unread-transcripts">1<' in page
    assert (status, statuses, unread) == (
        1,
        {KEY: "read", "projects/-r-app/t.jsonl": "failed"},
        True,
    )


def test_run_locked(tmp_path: Path) -> None:
    """A second `collect` while a run holds the lock exits with status 2 and writes no folder."""
    claude, data = tmp_path / "claude", tmp_path / "data"
    write(claude, "-r-app/s.jsonl", assistant("m1"))
    with run.locked(data):
        status = main(["collect", "--claude-dir", str(claude), "--data-dir", str(data)])
    assert (status, list(data.glob("runs/*"))) == (2, [])


def test_run_partial(tmp_path: Path) -> None:
    """A folder under `runs/` without a manifest: the store ignores it; the next run removes it."""
    claude, data = tmp_path / "claude", tmp_path / "data"
    write(claude, "-r-app/s.jsonl", assistant("m1"))
    collect(claude, data)
    write(tmp_path / "other", "-r-app/t.jsonl", assistant("x1", session="t"))
    folder, _ = run.collect(tmp_path / "other", tmp_path / "elsewhere", settle=0)
    (folder / "manifest.json").unlink()
    folder.rename(data / "runs" / "junk")
    assert requests(data) == [("m1", 1)]
    collect(claude, data, later=1)
    assert not (data / "runs" / "junk").exists()


def test_run_facts_version(tmp_path: Path) -> None:
    """An only run of facts version 1, without refusals: the next reads all; each fact once."""
    claude, data = tmp_path / "claude", tmp_path / "data"
    refused = refusal("u1", "seven_day", "10:01", "2026-11-26T08:00")
    write(claude, "-r-app/s.jsonl", assistant("m1"), refused)
    collect(claude, data)
    [folder] = data.glob("runs/*")
    (folder / "refusals.parquet").unlink()
    manifest = json.loads((folder / "manifest.json").read_text("utf-8")) | {"facts_version": 1}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    start = collect(claude, data, later=1)["transcripts"][KEY]["start"]
    counts = "select (select count(*) from requests), (select count(*) from refusals)"
    assert (start, store.connect(data).sql(counts).fetchall()) == (0, [(1, 1)])


def test_billing_day_refused(tmp_path: Path) -> None:
    """The billing days 0 and 32 refuse `collect` with status 2, and leave no run folder."""
    claude, data = tmp_path / "claude", tmp_path / "data"
    write(claude, "-r-app/s.jsonl", assistant("m1"))
    arguments = ["collect", "--claude-dir", str(claude), "--data-dir", str(data), "--billing-day"]
    statuses = [main([*arguments, day]) for day in ("0", "32")]
    assert (statuses, list(data.glob("runs/*"))) == ([2, 2], [])


def test_report_without_run(tmp_path: Path) -> None:
    """`report` before any run is refused with status 2, and makes no data directory."""
    status = main(["report", "--data-dir", str(tmp_path / "data")])
    assert (status, (tmp_path / "data").exists()) == (2, False)


def test_stray_file_in_runs(tmp_path: Path) -> None:
    """A file under `runs/` that is no run's folder: a run goes on, and leaves it there."""
    claude, data = tmp_path / "claude", tmp_path / "data"
    write(claude, "-r-app/s.jsonl", assistant("m1"))
    stray = data / "runs" / "notes.txt"
    stray.parent.mkdir(parents=True)
    stray.write_text("x", encoding="utf-8")
    collect(claude, data)
    assert (stray.exists(), requests(data)) == (True, [("m1", 1)])

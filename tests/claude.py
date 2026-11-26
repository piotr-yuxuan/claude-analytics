"""Synthetic records and transcripts, written into a Claude directory under a test's own path."""

import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from claude_analytics import run, store

if TYPE_CHECKING:
    from pathlib import Path

    import duckdb

# A record's defaults; any other key that a builder is given goes to the record's top level.
DEFAULTS = {
    "session": "s",
    "at": "10:00",
    "model": "claude-opus-5-5",
    "stop": "end_turn",
    "input": 2,
    "write_5m": 0,
    "write_1h": 0,
    "read": 0,
    "output": 10,
    "speed": "standard",
}


def instant(at: str) -> str:
    """Return the timestamp of a time, `HH:MM` on 2026-11-25 or `YYYY-MM-DDTHH:MM`, in UTC."""
    return f"{at if 'T' in at else '2026-11-25T' + at}:00Z"


def assistant(message_id: str, *content: dict, **given: object) -> dict:
    """Return a record of the response `message_id`, its usage and attributes from `given`."""
    known = DEFAULTS | given
    usage = {
        "input_tokens": known["input"],
        "cache_read_input_tokens": known["read"],
        "output_tokens": known["output"],
        "cache_creation": {
            "ephemeral_5m_input_tokens": known["write_5m"],
            "ephemeral_1h_input_tokens": known["write_1h"],
        },
        "output_tokens_details": {"thinking_tokens": known.get("thinking", 0)},
        "speed": known["speed"],
    }
    message = {"id": message_id, "model": known["model"], "stop_reason": known["stop"]}
    return {
        "type": "assistant",
        "sessionId": known["session"],
        "timestamp": instant(str(known["at"])),
        "cwd": "/r/app",
        "version": "2.1.330",
        "entrypoint": "cli",
        "gitBranch": "main",
        "message": message | {"usage": usage, "content": list(content) or [{"type": "text"}]},
    } | {key: value for key, value in given.items() if key not in DEFAULTS | {"thinking": 0}}


def spending(message_id: str, dollars: float, at: str, **given: object) -> dict:
    """Return a response on claude-opus-5-5 whose output alone spends `dollars`, $20 a million."""
    return assistant(message_id, input=0, output=round(dollars * 1e6 / 20), at=at, **given)


def use(tool: str, tool_id: str, **tool_input: object) -> dict:
    """Return a tool use, the content of an assistant record."""
    return {"type": "tool_use", "id": tool_id, "name": tool, "input": tool_input}


def result(tool_id: str, *, at: str = "10:00", error: bool = False, **top: object) -> dict:
    """Return a user record holding the result of the call `tool_id`."""
    block = {"type": "tool_result", "tool_use_id": tool_id, "content": "out", "is_error": error}
    return {
        "type": "user",
        "sessionId": top.pop("session", "s"),
        "timestamp": f"2026-11-25T{at}:00Z",
        "message": {"role": "user", "content": [block]},
    } | top


def refusal(uuid: str, kind: str, at: str, reset: str | int, session: str = "s") -> dict:
    """Return an API error's record of a refusal by the limit `kind`, extra usage off.

    The reset is a time as `at` is, or the integer that the record gives.
    """
    resets = reset if isinstance(reset, int) else datetime.fromisoformat(instant(reset)).timestamp()
    return {
        "type": "assistant",
        "uuid": uuid,
        "sessionId": session,
        "timestamp": instant(at),
        "isApiErrorMessage": True,
        "error": "rate_limit",
        "apiErrorStatus": 429,
        "apiError": "You have reached your limit.",
        "message": {"id": uuid, "model": "<synthetic>", "content": [{"type": "text"}]},
        "quotaLimits": {
            "status": "rejected",
            "rateLimitType": kind,
            "resetsAt": int(resets),
            "isUsingOverage": False,
            "overageStatus": "rejected",
            "overageDisabledReason": "org_level_disabled",
        },
    }


def lines(*records: dict) -> str:
    """Write records as compact JSON lines, as Claude Code writes them."""
    return "".join(json.dumps(record, separators=(",", ":")) + "\n" for record in records)


def write(claude: Path, relative: str, *records: dict) -> Path:
    """Write records as the lines of a transcript under a Claude directory's projects."""
    path = claude / "projects" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(lines(*records), encoding="utf-8")
    return path


def collect(claude: Path, data: Path, *, later: int = 0, settle: float = 0) -> dict:
    """Make a run `later` seconds from now, files idle after `settle` seconds; its manifest."""
    moment = datetime.now(UTC) + timedelta(seconds=later)
    return run.collect(claude, data, settle=settle, now=moment)[1]


def stored(tmp_path: Path, *transcripts: tuple[str, list[dict]]) -> duckdb.DuckDBPyConnection:
    """Write transcripts under a test's path, make a run of them, and open its store in UTC."""
    for relative, records in transcripts:
        write(tmp_path / "claude", relative, *records)
    collect(tmp_path / "claude", tmp_path / "data")
    return store.connect(tmp_path / "data", periods=store.Periods("UTC"))

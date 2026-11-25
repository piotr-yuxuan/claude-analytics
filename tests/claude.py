"""Synthetic records and transcripts, written into a Claude directory under a test's own path."""

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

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
        "timestamp": f"2026-11-25T{known['at']}:00Z",
        "cwd": "/r/app",
        "version": "2.1.330",
        "entrypoint": "cli",
        "gitBranch": "main",
        "message": message | {"usage": usage, "content": list(content) or [{"type": "text"}]},
    } | {key: value for key, value in given.items() if key not in DEFAULTS | {"thinking": 0}}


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


def write(claude: Path, relative: str, *records: dict) -> Path:
    """Write records as the compact JSON lines of a transcript, as Claude Code writes them."""
    path = claude / "projects" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = (json.dumps(record, separators=(",", ":")) + "\n" for record in records)
    path.write_text("".join(lines), encoding="utf-8")
    return path

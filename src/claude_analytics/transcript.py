"""Claude Code's transcripts read into rows of facts: the only module that knows their formats.

Records are untrusted: every field is checked for its type, and a missing one gives nothing.
"""

import contextlib
import json
import re
import shlex
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import pyarrow as pa

if TYPE_CHECKING:
    from pathlib import Path

# The transcripts under a Claude directory: main threads, subagents, workflows' agents.
PATTERNS = (
    "projects/*/*.jsonl",
    "projects/*/*/subagents/agent-*.jsonl",
    "projects/*/*/subagents/workflows/*/agent-*.jsonl",
)
API_REQUEST = b'{"type":"api-request",'
RECORD = re.compile(rb'"type"\s*:\s*"(?:assistant|user|custom-title)"')
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
# A limit's kind, or the status or reason of extra usage, that a refusal gives as a label.
LABEL = re.compile(r"[a-z0-9_]{1,64}")
WEEK = 7 * 24 * 60 * 60
FILE_KEYS = ("file_path", "notebook_path", "filePath")
TEXT, COUNT, TIME = pa.string(), pa.int64(), pa.timestamp("ms", tz="UTC")
THREAD = ("agent", "kind", "agent_type", "description", "spawning_call", "workflow", "label")
SCHEMAS = {
    "responses": pa.schema(
        [
            ("message_id", TEXT),
            ("session", TEXT),
            ("agent", TEXT),
            ("time", TIME),
            *[(name, TEXT) for name in ("model", "effort", "speed", "skill", "plugin", "cwd")],
            *[(name, TEXT) for name in ("git_branch", "version", "entrypoint", "stop_reason")],
            *[(name, COUNT) for name in ("input_tokens", "cache_write_5m", "cache_write_1h")],
            *[(name, COUNT) for name in ("cache_read", "output_tokens", "thinking_tokens")],
        ]
    ),
    "call_uses": pa.schema(
        [
            *[(name, TEXT) for name in ("tool_use_id", "session", "agent", "message_id")],
            ("time", TIME),
            ("tool", TEXT),
            ("server", TEXT),
            ("target", TEXT),
            ("names_file", pa.bool_()),
            ("input_chars", COUNT),
        ]
    ),
    "call_results": pa.schema(
        [
            ("tool_use_id", TEXT),
            ("time", TIME),
            ("status", TEXT),
            ("result_chars", COUNT),
            ("spawned_agent", TEXT),
        ]
    ),
    "threads": pa.schema([(name, TEXT) for name in ("session", *THREAD, "phase")]),
    "titles": pa.schema([("session", TEXT), ("title", TEXT), ("byte_offset", COUNT)]),
    "refusals": pa.schema(
        [
            *[(name, TEXT) for name in ("uuid", "session", "agent")],
            ("time", TIME),
            ("kind", TEXT),
            ("resets_at", TIME),
            ("using_overage", pa.bool_()),
            *[(name, TEXT) for name in ("overage_status", "overage_disabled_reason")],
        ]
    ),
}
# The facts version that added each table written since the first.
SINCE = {"refusals": 2}


def text(value: object) -> str | None:
    """Return the value if it is a string."""
    return value if isinstance(value, str) else None


def mapping(value: object) -> dict:
    """Return the value if it is a JSON object, else an empty one."""
    return value if isinstance(value, dict) else {}


def count(given: dict, key: str) -> int:
    """Return a count of tokens that a usage gives, 0 when it gives none."""
    value = given.get(key)
    return value if isinstance(value, int) else 0


def moment(value: object) -> datetime | None:
    """Return a record's time, from its ISO 8601 timestamp."""
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def chars(value: object) -> int:
    """Count the characters of a value written as compact JSON."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def settled_end(chunk: bytes, *, idle: bool) -> int:
    """Find where the settled lines of a chunk end, from a line's start to its file's end.

    A line is settled when it is complete and at or before the chunk's last `api-request` line,
    every line before which is complete, or when it is complete and its file idle.
    """
    if idle:
        return chunk.rfind(b"\n") + 1
    start = chunk.rfind(b"\n" + API_REQUEST) + 1
    if start == 0 and not chunk.startswith(API_REQUEST):
        return 0
    return chunk.find(b"\n", start) + 1 or start


def thread(path: Path) -> dict[str, object]:
    """Describe a transcript's thread from its path, its meta file and its workflow's journal."""
    workflow = path.parent.name if path.parent.parent.name == "workflows" else None
    if workflow is None and path.parent.name != "subagents":
        return {"session": path.stem, "agent": "", "kind": "main"}
    agent = path.stem.removeprefix("agent-")
    meta_file, journal = path.with_name(f"{path.stem}.meta.json"), path.with_name("journal.jsonl")
    meta = mapping(json.loads(meta_file.read_bytes())) if meta_file.exists() else {}
    entries = journal.read_bytes().splitlines() if workflow and journal.exists() else []
    started = next(
        (
            entry
            for entry in map(mapping, map(json.loads, filter(None, entries)))
            if entry.get("type") == "started" and entry.get("agentId") == agent
        ),
        {},
    )
    return {
        "session": path.parents[3 if workflow else 1].name,
        "agent": agent,
        "kind": "workflow" if workflow else "agent",
        "agent_type": text(meta.get("agentType")),
        "description": text(meta.get("description")),
        "spawning_call": text(meta.get("toolUseId")),
        "workflow": workflow,
        "label": text(started.get("label")),
        "phase": text(meta.get("workflowPhase")) or text(started.get("phase")),
    }


def target(tool_input: object) -> dict[str, object]:
    """Find what a call names: a path, a command's first program, a host, a skill or an agent type.

    A command's first program comes past leading `NAME=value` assignments and `cd <dir> &&` or
    `;`, without its directory; an unclosed quote before it, or a malformed address, names nothing.
    """
    given = mapping(tool_input)
    path = next(filter(None, (text(given.get(key)) for key in FILE_KEYS)), None)
    command, url, named = text(given.get("command")), text(given.get("url")), None
    if path:
        return {"target": path, "names_file": True}
    if command:
        words = shlex.shlex(command, posix=True, punctuation_chars=True)
        with contextlib.suppress(ValueError):
            for word in words:
                if word == "cd":
                    next(words, None)
                elif not ASSIGNMENT.match(word) and word.strip("();&|"):
                    named = word.rsplit("/", 1)[-1] or None
                    break
    elif url:
        with contextlib.suppress(ValueError):
            named = urlsplit(url).hostname
    else:
        named = text(given.get("skill")) or text(given.get("subagent_type"))
    return {"target": named, "names_file": False}


def respond(record: dict, session: str, agent: str) -> tuple[dict, dict, list[dict]]:
    """Read an assistant record: its response's row, its output, and its calls.

    The row is as the response's first record gives it; the output, empty without a stop reason,
    stands for the response's if this record is the last to give one. A tool's server is
    `mcp:<server>` for an MCP server's, `lsp` for the LSP tool, to which the store adds the
    language of the file that the call names, else `builtin`.
    """
    message = mapping(record.get("message"))
    usage, message_id = mapping(message.get("usage")), text(message.get("id"))
    writes, time = mapping(usage.get("cache_creation")), moment(record.get("timestamp"))
    first = {
        "message_id": message_id,
        "session": session,
        "agent": agent,
        "time": time,
        "model": text(message.get("model")),
        "speed": text(usage.get("speed")) or "standard",
        "input_tokens": count(usage, "input_tokens"),
        "cache_write_5m": count(writes, "ephemeral_5m_input_tokens")
        if writes
        else count(usage, "cache_creation_input_tokens"),
        "cache_write_1h": count(writes, "ephemeral_1h_input_tokens"),
        "cache_read": count(usage, "cache_read_input_tokens"),
        "output_tokens": None,
        "thinking_tokens": None,
        "stop_reason": None,
    } | {
        name: text(record.get(key))
        for name, key in (
            ("effort", "effort"),
            ("skill", "attributionSkill"),
            ("plugin", "attributionPlugin"),
            ("cwd", "cwd"),
            ("git_branch", "gitBranch"),
            ("version", "version"),
            ("entrypoint", "entrypoint"),
        )
    }
    thinking = mapping(usage.get("output_tokens_details")).get("thinking_tokens")
    output = {
        "output_tokens": count(usage, "output_tokens"),
        "thinking_tokens": thinking if isinstance(thinking, int) else None,
        "stop_reason": text(message.get("stop_reason")),
    }
    content = message.get("content")
    uses = [
        {
            "tool_use_id": text(use.get("id")),
            "session": session,
            "agent": agent,
            "message_id": message_id,
            "time": time,
            "tool": name,
            "server": ("mcp:" + name.removeprefix("mcp__").split("__", 1)[0])
            if name.startswith("mcp__")
            else ("lsp" if name == "LSP" else "builtin"),
            "input_chars": chars(use.get("input")),
        }
        | target(use.get("input"))
        for use in map(mapping, content if isinstance(content, list) else [])
        if use.get("type") == "tool_use"
        for name in [text(use.get("name")) or ""]
    ]
    return first, output if output["stop_reason"] else {}, uses


def results(record: dict) -> list[dict]:
    """Read the call results of a user record, with their status and the agent they started.

    The status is `interrupted` for the denial kind of that name, `denied` for any other, `error`
    when the result says so, else `ok`.
    """
    content, outcome = mapping(record.get("message")).get("content"), record.get("toolUseResult")
    denial = text(record.get("toolDenialKind"))
    return [
        {
            "tool_use_id": text(block.get("tool_use_id")),
            "time": moment(record.get("timestamp")),
            "status": ("interrupted" if denial == "interrupted" else "denied")
            if denial
            else ("error" if block.get("is_error") is True else "ok"),
            "result_chars": chars(block.get("content")),
            "spawned_agent": text(mapping(outcome).get("agentId")),
        }
        for block in map(mapping, content if isinstance(content, list) else [])
        if block.get("type") == "tool_result"
    ]


def refusals(record: dict, session: str, agent: str) -> list[dict]:
    """Read a record into the refusal of a usage limit, if it is one, by its `uuid`.

    It is one when marked as an API error with the error `rate_limit`, and the limit's state, in
    `quotaLimits` else `apiErrorParams.rate_limit_info`, names a kind. A kind, status or reason is
    kept only as a label; a reset, as an integer of seconds after the refusal, a week at most.
    """
    if record.get("isApiErrorMessage") is not True or record.get("error") != "rate_limit":
        return []
    given = mapping(record.get("quotaLimits")) or mapping(
        mapping(record.get("apiErrorParams")).get("rate_limit_info")
    )
    labels = {
        name: value if isinstance(value, str) and LABEL.fullmatch(value) else None
        for name, key in (
            ("kind", "rateLimitType"),
            ("overage_status", "overageStatus"),
            ("overage_disabled_reason", "overageDisabledReason"),
        )
        for value in [given.get(key)]
    }
    time, reset = moment(record.get("timestamp")), given.get("resetsAt")
    named = isinstance(reset, int) and time is not None and 0 < reset - time.timestamp() <= WEEK
    using, uuid = given.get("isUsingOverage"), text(record.get("uuid"))
    row = {
        "uuid": uuid,
        "session": session,
        "agent": agent,
        "time": time,
        "resets_at": datetime.fromtimestamp(reset, UTC) if named else None,
        "using_overage": using if isinstance(using, bool) else None,
    }
    return [row | labels] if labels["kind"] and uuid else []


def facts(path: Path, chunk: bytes, offset: int) -> dict[str, list[dict]]:
    """Read the complete lines of a chunk of a transcript into rows, by table.

    The offset is the chunk's start in its file. A row's session is the one its record names, as
    copies of a parent's records keep theirs; a line that is not JSON raises a ValueError.
    """
    about = thread(path)
    own, agent = str(about["session"]), str(about["agent"])
    rows: dict[str, list[dict]] = {table: [] for table in SCHEMAS}
    responses: dict[str, dict] = {}
    attributed: dict[str, str | None] = {}
    position = offset
    for line in chunk.splitlines(keepends=True):
        start, position = position, position + len(line)
        record = mapping(json.loads(line)) if RECORD.search(line) else {}
        session, title = text(record.get("sessionId")) or own, text(record.get("customTitle"))
        rows["refusals"] += refusals(record, session, agent)
        # An API error's record, and any response that Claude Code writes itself, is no request.
        synthetic = mapping(record.get("message")).get("model") == "<synthetic>"
        synthetic |= record.get("isApiErrorMessage") is True
        if record.get("type") == "custom-title" and title and session == own and not agent:
            rows["titles"].append({"session": own, "title": title, "byte_offset": start})
        elif record.get("type") == "assistant" and not synthetic:
            attributed.setdefault(session, text(record.get("attributionAgent")))
            first, output, uses = respond(record, session, agent)
            if first["message_id"]:
                responses.setdefault(first["message_id"], first).update(output)
            rows["call_uses"] += uses
        elif record.get("type") == "user":
            rows["call_results"] += results(record)
    rows["responses"] = list(responses.values())
    rows["threads"] = [
        about | {"session": session, "agent_type": about.get("agent_type") or kind}
        for session, kind in attributed.items()
    ]
    return rows

"""The scenarios of docs/concepts.md that the facts of one transcript decide."""

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from claude_analytics.transcript import facts
from tests.claude import assistant, refusal, result, use, write

if TYPE_CHECKING:
    from pathlib import Path


def read(path: Path) -> dict[str, list[dict]]:
    """Read a whole transcript into its facts."""
    return facts(path, path.read_bytes(), 0)


def outputs(tmp_path: Path, *records: dict) -> list[tuple[str, int | None]]:
    """Give the message id and output of each response that a main transcript holds."""
    rows = read(write(tmp_path, "-r-app/s.jsonl", *records))["responses"]
    return [(row["message_id"], row["output_tokens"]) for row in rows]


PLACEHOLDERS = [assistant("msg_2", stop=None, output=8, read=500) for _ in range(3)]
ONE_RESPONSE = [
    assistant("msg_1", stop=None, output=8),
    assistant("msg_1", stop=None, output=8),
    assistant("msg_1", output=456),
]
PER_RECORD = 8 + 8 + 456  # what counting each record of `msg_1` would give


def test_request_counted_once(tmp_path: Path) -> None:
    """Records of `msg_1` with output 8, 8 and 456, the last with a stop reason: output 456."""
    assert outputs(tmp_path, *ONE_RESPONSE) == [("msg_1", 456)]


def test_request_counted_per_record(tmp_path: Path) -> None:
    """Rejected: output 472 for `msg_1`."""
    assert sum(output or 0 for _, output in outputs(tmp_path, *ONE_RESPONSE)) != PER_RECORD


def test_request_output_unknown(tmp_path: Path) -> None:
    """Records of `msg_2`, none giving a stop reason: output and thinking unknown, input known."""
    [row] = read(write(tmp_path, "-r-app/s.jsonl", *PLACEHOLDERS))["responses"]
    assert (row["output_tokens"], row["thinking_tokens"], row["cache_read"]) == (None, None, 500)


def test_request_output_placeholder(tmp_path: Path) -> None:
    """Rejected: output 8 for `msg_2`."""
    assert ("msg_2", 8) not in outputs(tmp_path, *PLACEHOLDERS)


def test_request_api_error(tmp_path: Path) -> None:
    """A record of model `<synthetic>` that `isApiErrorMessage` marks, or not: no request."""
    error = assistant("e1", model="<synthetic>", isApiErrorMessage=True, input=0, output=0)
    unmarked = assistant("e2", model="<synthetic>", stop="stop_sequence", input=0, output=0)
    assert outputs(tmp_path, error, unmarked, assistant("msg_1")) == [("msg_1", 10)]


REFUSAL = refusal("u1", "seven_day", "2026-11-20T10:00", 1795334400)
REFUSED = {
    "uuid": "u1",
    "session": "s",
    "agent": "",
    "time": datetime(2026, 11, 20, 10, tzinfo=UTC),
    "kind": "seven_day",
    "resets_at": datetime(2026, 11, 22, 8, tzinfo=UTC),
    "using_overage": False,
    "overage_status": "rejected",
    "overage_disabled_reason": "org_level_disabled",
}


def test_limit_refusal(tmp_path: Path) -> None:
    """`rate_limit`, 429 and `quotaLimits` naming `seven_day`: one refusal of it, no request."""
    rows = read(write(tmp_path, "-r-app/s.jsonl", REFUSAL))
    assert (rows["refusals"], rows["responses"]) == ([REFUSED], [])


def test_limit_rate_limit_info(tmp_path: Path) -> None:
    """The state in `apiErrorParams.rate_limit_info` and no `quotaLimits`: the same refusal."""
    record = {key: value for key, value in REFUSAL.items() if key != "quotaLimits"}
    record["apiErrorParams"] = {"rate_limit_info": REFUSAL["quotaLimits"]}
    assert read(write(tmp_path, "-r-app/s.jsonl", record))["refusals"] == [REFUSED]


def test_limit_other_error(tmp_path: Path) -> None:
    """Rejected: a refusal from the error `server_error`, or from `rate_limit` without a kind."""
    other = REFUSAL | {"uuid": "u2", "error": "server_error"}
    kindless = REFUSAL | {"uuid": "u3", "quotaLimits": {"resetsAt": 1795334400}}
    assert read(write(tmp_path, "-r-app/s.jsonl", other, kindless))["refusals"] == []


PARTS = ("session", "agent", "kind", "agent_type", "description", "spawning_call", "workflow")


def threads(path: Path) -> list[dict]:
    """Give the identity, kind and parts of the threads that a transcript holds."""
    return [
        {key: row.get(key) for key in (*PARTS, "label", "phase")} for row in read(path)["threads"]
    ]


def test_thread_main(tmp_path: Path) -> None:
    """Records with no agent id in `s`'s transcript: thread `(s, )`, kind `main`."""
    path = write(tmp_path, "-r-app/s.jsonl", assistant("msg_1"))
    assert [(row["session"], row["agent"], row["kind"]) for row in threads(path)] == [
        ("s", "", "main")
    ]


def test_thread_agent(tmp_path: Path) -> None:
    """A subagent's transcript beside its meta file: its type, description and spawning call."""
    path = write(tmp_path, "-r-app/s/subagents/agent-a1.jsonl", assistant("m", agentId="a1"))
    meta = {"agentType": "Explore", "description": "Find the parser", "toolUseId": "toolu_9"}
    path.with_name("agent-a1.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    parts = ("s", "a1", "agent", "Explore", "Find the parser", "toolu_9", None)
    assert threads(path) == [dict(zip(PARTS, parts, strict=True)) | {"label": None, "phase": None}]


def test_thread_workflow(tmp_path: Path) -> None:
    """A workflow's agent and its journal's `started` entry: its workflow, label and phase."""
    path = write(tmp_path, "-r-app/s/subagents/workflows/wf_1/agent-a2.jsonl", assistant("m"))
    started = {"type": "started", "agentId": "a2", "label": "review:bugs", "phase": "Review"}
    write(tmp_path, "-r-app/s/subagents/workflows/wf_1/journal.jsonl", {"type": "x"}, started)
    parts = dict(zip(PARTS, ("s", "a2", "workflow", None, None, None, "wf_1"), strict=True))
    assert threads(path) == [parts | {"label": "review:bugs", "phase": "Review"}]


def test_title_own(tmp_path: Path) -> None:
    """`f`'s transcript titles `f` `Review` and its parent `s` ``: `f`'s title only."""
    titles = [{"type": "custom-title", "customTitle": "", "sessionId": "s"}]
    titles += [{"type": "custom-title", "customTitle": "Review", "sessionId": "f"}]
    rows = read(write(tmp_path, "-r-app/f.jsonl", *titles))["titles"]
    assert [(row["session"], row["title"]) for row in rows] == [("f", "Review")]


def call(tmp_path: Path, tool_use: dict, *records: dict) -> dict:
    """Read the use and the result of one call from a main transcript."""
    rows = read(write(tmp_path, "-r-app/s.jsonl", assistant("msg_1", tool_use), *records))
    return rows["call_uses"][0] | (rows["call_results"] or [{}])[0]


def test_call_mcp(tmp_path: Path) -> None:
    """An MCP tool's server is the part of its name between `mcp__` and the next `__`."""
    tool = "mcp__plugin_codegraph_codegraph__codegraph_explore"
    assert call(tmp_path, use(tool, "t1", query="x"))["server"] == "mcp:plugin_codegraph_codegraph"


def test_call_error(tmp_path: Path) -> None:
    """A result with `is_error` true and no denial kind: status `error`."""
    assert call(tmp_path, use("Read", "t1"), result("t1", error=True))["status"] == "error"


def test_call_denied(tmp_path: Path) -> None:
    """A result with `is_error` true and the denial kind `permission-rule`: status `denied`."""
    denied = result("t1", error=True, toolDenialKind="permission-rule")
    assert call(tmp_path, use("Bash", "t1"), denied)["status"] == "denied"


def test_call_interrupted(tmp_path: Path) -> None:
    """A result with the denial kind `interrupted`: status `interrupted`."""
    interrupted = result("t1", error=True, toolDenialKind="interrupted")
    assert call(tmp_path, use("Bash", "t1"), interrupted)["status"] == "interrupted"


def test_call_target_command(tmp_path: Path) -> None:
    """Command `cd /r && FOO=1 uv run pytest -q`: target `uv`."""
    command = use("Bash", "t1", command="cd /r && FOO=1 uv run pytest -q")
    assert call(tmp_path, command)["target"] == "uv"


def test_call_target_assignment(tmp_path: Path) -> None:
    """Rejected: for `TOKEN=abc123 curl https://x`, a target that holds `abc123`."""
    command = use("Bash", "t1", command="TOKEN=abc123 curl https://x")
    assert "abc123" not in str(call(tmp_path, command)["target"])


def test_spaced_json(tmp_path: Path) -> None:
    """A record written as JSON with spaces after its colons and commas is read as one."""
    path = tmp_path / "s.jsonl"
    path.write_text(json.dumps(assistant("msg_1")) + "\n", encoding="utf-8")
    assert [row["message_id"] for row in read(path)["responses"]] == ["msg_1"]


def test_space_before_colon(tmp_path: Path) -> None:
    """Records written with a space before their colons are read: a response and a refusal."""
    path = tmp_path / "s.jsonl"
    spaced = (json.dumps(record, separators=(",", " : ")) for record in (assistant("m1"), REFUSAL))
    path.write_text("\n".join(spaced) + "\n", encoding="utf-8")
    rows = read(path)
    found = (
        [row["message_id"] for row in rows["responses"]],
        [row["uuid"] for row in rows["refusals"]],
    )
    assert found == (["m1"], ["u1"])


def test_malformed_url(tmp_path: Path) -> None:
    """A fetch of a malformed address names nothing, and the rest of its transcript is read."""
    row = call(tmp_path, use("WebFetch", "t1", url="http://[x", prompt="p"), result("t1"))
    assert (row["target"], row["status"]) == (None, "ok")

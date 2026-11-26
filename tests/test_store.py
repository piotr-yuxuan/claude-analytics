"""The scenarios of docs/concepts.md that the store's views decide, and the store's lack of text."""

from typing import TYPE_CHECKING

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from claude_analytics import store
from tests.claude import assistant, collect, refusal, result, spending, stored, use, write

if TYPE_CHECKING:
    from pathlib import Path

MAIN = "-r-app/s.jsonl"
FORK = [
    (MAIN, [assistant("msg_1", at="10:00")]),
    ("-r-app/f.jsonl", [assistant("msg_1", session="f"), assistant("m2", session="f", at="11:00")]),
]
# Input totals 100,000, 101,000 and 102,000, each written for an hour, 2 then 30 minutes apart.
THREAD = [
    assistant("m1", input=0, output=0, write_1h=100_000),
    assistant("m2", input=0, output=0, write_1h=101_000, at="10:02"),
    assistant("m3", input=0, output=0, write_1h=102_000, at="10:32"),
]
# Under 5 minutes the requests write 100,000, 1,000 and 102,000 and the second reads 100,000; under
# 1 hour they write 100,000, 1,000 and 1,000, the second and third reading 100,000 and 101,000.
FIVE = ((100_000 + 1_000 + 102_000) * 5 + 100_000 * 0.20) / 1e6
HOUR = ((100_000 + 1_000 + 1_000) * 8 + (100_000 + 101_000) * 0.20) / 1e6


def query(tmp_path: Path, sql: str, *records: dict) -> list[tuple]:
    """Ask a store holding one main transcript of the records."""
    return stored(tmp_path, (MAIN, list(records))).sql(sql).fetchall()


def test_request_input_total(tmp_path: Path) -> None:
    """Usage input 2, cache write 1 hour 16,845, cache read 35,767: input total 52,614."""
    response = assistant("msg_1", input=2, write_1h=16_845, read=35_767)
    assert query(tmp_path, "select input_total from requests", response) == [(52_614,)]


def test_request_copied(tmp_path: Path) -> None:
    """`msg_1` in `s`, begun at 10:00, and `f`, forked at 11:00 and naming `f`: a request of `s`."""
    rows = stored(tmp_path, *FORK).sql("select session from requests where message_id = 'msg_1'")
    assert rows.fetchall() == [("s",)]


def test_request_copied_twice(tmp_path: Path) -> None:
    """Rejected: `msg_1` counted in `s` and in `f`."""
    rows = stored(tmp_path, *FORK).sql("select session from requests where message_id = 'msg_1'")
    assert sorted(rows.fetchall()) != [("f",), ("s",)]


def test_request_working_directory(tmp_path: Path) -> None:
    """Responses naming `/r/app` then `/r/app/docs`: each under its own, both under `/r/app`."""
    responses = [assistant("m1", cwd="/r/app"), assistant("m2", cwd="/r/app/docs", at="10:05")]
    rows = query(tmp_path, "select cwd, project from requests order by time", *responses)
    assert rows == [("/r/app", "/r/app"), ("/r/app/docs", "/r/app")]


def project(tmp_path: Path, cwd: str) -> list[tuple]:
    """Give the project of a session whose first record names the working directory."""
    return query(tmp_path, "select project from sessions", assistant("m1", cwd=cwd))


def test_project_worktree(tmp_path: Path) -> None:
    """First record's working directory `/r/app/.worktree/001-first`: project `/r/app`."""
    assert project(tmp_path, "/r/app/.worktree/001-first") == [("/r/app",)]


def test_project_worktree_subdirectory(tmp_path: Path) -> None:
    """`/r/app/.worktree/001-first/src`: project `/r/app`."""
    assert project(tmp_path, "/r/app/.worktree/001-first/src") == [("/r/app",)]


def test_project_subdirectory(tmp_path: Path) -> None:
    """`/r/app/docs`: project `/r/app/docs`."""
    assert project(tmp_path, "/r/app/docs") == [("/r/app/docs",)]


def test_call_missing(tmp_path: Path) -> None:
    """A tool use with no result in the store: status `missing`."""
    response = assistant("m1", use("Read", "t1", file_path="a.py"))
    assert query(tmp_path, "select status from calls", response) == [("missing",)]


def test_call_lsp(tmp_path: Path) -> None:
    """Tool `LSP` naming `src/main.rs`: server `lsp:Rust`."""
    response = assistant("m1", use("LSP", "t1", operation="hover", filePath="src/main.rs"))
    assert query(tmp_path, "select server from calls", response, result("t1")) == [("lsp:Rust",)]


def test_spend_read(tmp_path: Path) -> None:
    """One million cache-read tokens on `claude-opus-5-5` at standard speed: spend $0.20."""
    response = assistant("m1", input=0, output=0, read=1_000_000)
    assert query(tmp_path, "select spend from requests", response) == [(pytest.approx(0.20),)]


def test_spend_fast(tmp_path: Path) -> None:
    """The same tokens at fast speed: spend $0.40."""
    response = assistant("m1", input=0, output=0, read=1_000_000, speed="fast")
    assert query(tmp_path, "select spend from requests", response) == [(pytest.approx(0.40),)]


def test_spend_unknown_as_zero(tmp_path: Path) -> None:
    """Rejected: a request on a model without a price, its spend counted as $0."""
    response = assistant("m1", model="claude-unpriced")
    assert query(tmp_path, "select spend from requests", response) != [(0,)]


def test_spend_unknown_in_total(tmp_path: Path) -> None:
    """A total over a request of $2 and one without a price: at least $2, one request unpriced."""
    priced = assistant("m1", input=0, output=100_000)
    responses = [(MAIN, [priced, assistant("m2", model="claude-unpriced", at="10:01")])]
    total = store.breakdown(stored(tmp_path, *responses), "project")
    assert total.select("spend, unpriced").fetchall() == [(pytest.approx(2.0), 1)]


def test_estimated_spend_unknown_output(tmp_path: Path) -> None:
    """Outputs of 1,000 and 3,000 tokens, a third unknown of input total 0: 2,000 tokens at $20."""
    known = [assistant("m1", input=0, output=1_000), assistant("m2", input=0, output=3_000)]
    unknown = assistant("m3", input=0, stop=None, at="10:02")
    sql = "select estimated_spend from estimated_spends where message_id = 'm3'"
    assert query(tmp_path, sql, *known, unknown) == [(pytest.approx(2_000 * 20 / 1e6),)]


def test_limit_refusal_copied(tmp_path: Path) -> None:
    """A refusal in `s`, begun at 10:00, and in `f`, forked from it at 11:00: a refusal of `s`."""
    copies = [refusal("u1", "seven_day", "10:05", "2026-11-26T08:00", session) for session in "sf"]
    own = (MAIN, [assistant("m1"), copies[0]])
    fork = ("-r-app/f.jsonl", [copies[1], assistant("m2", session="f", at="11:00")])
    assert stored(tmp_path, own, fork).sql("select session from refusals").fetchall() == [("s",)]


# Requests at 09:10, 13:00, 14:20 and 20:00.
CHAIN = [assistant(f"c{i}", at=at) for i, at in enumerate(("09:10", "13:00", "14:20", "20:00"))]
WEEKLY = [
    refusal("u1", "seven_day", "2026-11-21T20:00", "2026-11-22T08:00"),
    assistant("m1", at="2026-11-04T12:00"),
    assistant("m2", at="2026-11-25T12:00"),
]


def cycles(tmp_path: Path, kind: str, *records: dict) -> list[tuple]:
    """Give the start and end of each cycle of a limit, as `DD HH:MM`, in a store of the records."""
    sql = "select strftime(start, '%d %H:%M'), strftime(finish, '%d %H:%M') from cycles "
    connection = stored(tmp_path, (MAIN, list(records)))
    return connection.execute(sql + "where kind = ? order by start", [kind]).fetchall()


def test_cycle_five_hour_chain(tmp_path: Path) -> None:
    """A refusal at 23:00 naming 01:00: cycles from 09:10, 14:20 and 20:00, the last to 01:00."""
    refused = refusal("u1", "five_hour", "23:00", "2026-11-26T01:00")
    rows = cycles(tmp_path, "five_hour", *CHAIN, refused)
    assert rows == [("25 09:10", "25 14:10"), ("25 14:20", "25 19:20"), ("25 20:00", "26 01:00")]


def test_cycle_five_hour_reset(tmp_path: Path) -> None:
    """A refusal at 15:00 naming 18:00: cycles 09:10 to 13:00, 13:00 to 18:00, 20:00 to 01:00."""
    rows = cycles(tmp_path, "five_hour", *CHAIN, refusal("u1", "five_hour", "15:00", "18:00"))
    assert rows == [("25 09:10", "25 13:00"), ("25 13:00", "25 18:00"), ("25 20:00", "26 01:00")]


def test_cycle_five_hour_plain(tmp_path: Path) -> None:
    """Rejected: with that refusal, a cycle from 09:10 to 14:10."""
    rows = cycles(tmp_path, "five_hour", *CHAIN, refusal("u1", "five_hour", "15:00", "18:00"))
    assert ("25 09:10", "25 14:10") not in rows


def test_cycle_weekly(tmp_path: Path) -> None:
    """A reset named at 2026-11-22T08:00Z: requests in the cycles from 11-01 and from 11-22."""
    rows = cycles(tmp_path, "seven_day", *WEEKLY)
    assert rows == [("01 08:00", "08 08:00"), ("22 08:00", "29 08:00")]


def test_cycle_after_a_moved_reset(tmp_path: Path) -> None:
    """Named resets three days apart: the later's cycle begins at the earlier, not a week before."""
    moved = [refusal("u1", "seven_day", "2026-11-14T20:00", "2026-11-15T08:00")]
    moved += [refusal("u2", "seven_day", "2026-11-17T20:00", "2026-11-18T08:00")]
    rows = cycles(tmp_path, "seven_day", *moved, assistant("m1", at="2026-11-16T10:00"))
    assert rows == [("15 08:00", "18 08:00")]


def test_cycle_calendar_week(tmp_path: Path) -> None:
    """Rejected: the first request in a cycle that begins on Monday 2026-11-02."""
    assert not cycles(tmp_path, "seven_day", *WEEKLY)[0][0].startswith("02 ")


def test_limit_reset_milliseconds(tmp_path: Path) -> None:
    """Rejected: a refusal naming its reset in milliseconds, in a hit or blocking any time."""
    refused = refusal("u1", "seven_day", "2026-11-20T10:00", 1_795_334_400_000)
    sql = "select count(*), count(resets_at), (select count(*) from hits), "
    sql += "(select count(*) from blocked_periods), (select count(*) from blocked_sessions) "
    rows = query(tmp_path, sql + "from refusals", assistant("m1", at="2026-11-20T09:00"), refused)
    assert rows == [(1, 0, 0, 0, 0)]


def test_hit_one_reset(tmp_path: Path) -> None:
    """Refusals naming 21:30 in `s` at 20:45 and 20:46, and in `t`, without a request, at 20:47."""
    refused = [refusal(f"u{i}", "five_hour", f"20:4{i + 5}", "21:30") for i in range(2)]
    other = ("-r-app/t.jsonl", [refusal("u3", "five_hour", "20:47", "21:30", "t")])
    connection = stored(tmp_path, (MAIN, [assistant("m1", at="20:00"), *refused]), other)
    hits = "select strftime(first_refusal, '%H:%M'), refusals, sessions, hours * 60 from hits"
    sessions = "select session, round(hours * 60) from blocked_sessions order by session"
    assert connection.sql(hits).fetchall() == [("20:45", 3, 2, 45)]
    assert connection.sql(sessions).fetchall() == [("s", 45), ("t", 43)]


def test_blocked_by_day(tmp_path: Path) -> None:
    """A hit from 2026-11-21T20:00Z to its reset at 2026-11-22T08:00Z: 4 hours, then 8."""
    refused = refusal("u1", "seven_day", "2026-11-21T20:00", "2026-11-22T08:00")
    sql = "select strftime(start, '%d'), hours from blocked_periods where grain = 'day' order by 1"
    rows = query(tmp_path, sql, assistant("m1", at="2026-11-21T19:00"), refused)
    assert rows == [("21", 4), ("22", 8)]


def test_blocked_overlap(tmp_path: Path) -> None:
    """Hits of `five_hour` from 10:00 to 12:00 and of `seven_day` from 11:00 to 15:00: 5 hours."""
    five = refusal("u1", "five_hour", "10:00", "12:00")
    seven = refusal("u2", "seven_day", "11:00", "15:00")
    sql = "select (select hours from blocked_periods where grain = 'day'), hours "
    sql += "from blocked_sessions"
    assert query(tmp_path, sql, assistant("m1", at="09:00"), five, seven) == [(5, 5)]


def test_blocked_by_cycle(tmp_path: Path) -> None:
    """A cycle is blocked by its own limit's hits alone: 45 minutes, then 12 hours, nothing else."""
    days = ("2026-11-10T17:00", "2026-11-21T19:00", "2026-11-25T12:00")
    requests = [assistant(f"m{i}", at=at) for i, at in enumerate(days)]
    five = refusal("u1", "five_hour", "2026-11-10T20:45", "2026-11-10T21:30")
    seven = refusal("u2", "seven_day", "2026-11-21T20:00", "2026-11-22T08:00")
    sql = "select grain, strftime(start, '%d %H:%M'), round(hours * 60) from blocked_periods "
    rows = query(tmp_path, sql + "where grain like '%cycle' order by start", *requests, five, seven)
    assert rows == [("five_hour cycle", "10 16:30", 45), ("seven_day cycle", "15 08:00", 720)]


def test_blocked_dst_day(tmp_path: Path) -> None:
    """In Paris, 2026-10-25 lasts 25 hours, all blocked by a hit across it."""
    refused = refusal("u1", "seven_day", "2026-10-24T22:00", "2026-10-25T23:00")
    write(tmp_path / "claude", MAIN, assistant("m1", at="2026-10-24T21:00"), refused)
    collect(tmp_path / "claude", tmp_path / "data")
    paris = store.connect(tmp_path / "data", periods=store.Periods("Europe/Paris"))
    sql = "select strftime(start, '%d'), hours from blocked_periods where grain = 'day'"
    assert paris.sql(sql).fetchall() == [("25", 25)]


def test_blocked_billing_period(tmp_path: Path) -> None:
    """The billing day 31: 4 hours in the period begun on 10-31, 8 in that from 11-30 to 12-31."""
    refused = refusal("u1", "seven_day", "2026-11-29T20:00", "2026-11-30T08:00")
    write(tmp_path / "claude", MAIN, assistant("m1", at="2026-11-29T19:00"), refused)
    collect(tmp_path / "claude", tmp_path / "data")
    sql = "select strftime(start, '%m-%d'), strftime(finish, '%m-%d'), hours from blocked_periods "
    sql += "where grain = 'billing period' order by start"
    with_day = store.connect(tmp_path / "data", periods=store.Periods("UTC", 31)).sql(sql)
    without = store.connect(tmp_path / "data", periods=store.Periods("UTC")).sql(sql)
    expected = [("10-31", "11-30", 4), ("11-30", "12-31", 8)]
    assert (with_day.fetchall(), without.fetchall()) == (expected, [])


def test_allowance_median(tmp_path: Path) -> None:
    """Weekly hits after $2,400, $2,700 and $2,800: $2,700, on three hits, 89% to 104% of it."""
    records = []
    for i, (amount, day) in enumerate(((2_400, "07"), (2_700, "14"), (2_800, "21"))):
        reset = f"2026-11-{int(day) + 1:02d}T08:00"
        records += [
            spending(f"m{i}", amount, f"2026-11-{day}T10:00"),
            refusal(f"u{i}", "seven_day", f"2026-11-{day}T20:00", reset),
        ]
    rows = query(tmp_path, "select allowance, hits, lowest, highest from allowances", *records)
    expected = (2_700, 3, pytest.approx(2_400 / 2_700), pytest.approx(2_800 / 2_700))
    assert rows == [expected]


# An allowance of `seven_day` of $100, then a cycle whose requests spend $30, $50 and $15.
SHARES = [
    spending("a", 100, "2026-11-21T10:00"),
    refusal("u1", "seven_day", "2026-11-21T20:00", "2026-11-22T08:00"),
    *(spending(f"m{i}", amount, f"2026-11-23T1{i}:00") for i, amount in enumerate((30, 50, 15))),
]
SHARED = "select seven_day_share from estimated_shares where message_id like 'm%' order by 1"


def test_estimated_share_before(tmp_path: Path) -> None:
    """An allowance of $100, then requests of $30, $50 and $15: shares of 0%, 30% and 80%."""
    rows = query(tmp_path, SHARED, *SHARES)
    assert rows == [(0,), (pytest.approx(0.3),), (pytest.approx(0.8),)]


def test_estimated_share_after(tmp_path: Path) -> None:
    """Rejected: shares of 30%, 80% and 95%."""
    rows = query(tmp_path, SHARED, *SHARES)
    assert rows != [(pytest.approx(0.3),), (pytest.approx(0.8),), (pytest.approx(0.95),)]


def test_fill_window(tmp_path: Path) -> None:
    """Input totals of 900,000 on `claude-opus-5-5` and 180,000 on `claude-haiku-4-5`: 90% each."""
    opus = assistant("m1", input=900_000)
    haiku = assistant("m2", model="claude-haiku-4-5", input=180_000, at="10:01")
    rows = query(tmp_path, "select fill from requests order by time", opus, haiku)
    assert rows == [(pytest.approx(0.9),)] * 2


def test_fill_unknown_model(tmp_path: Path) -> None:
    """A model without a context window: its fill unknown, in no band of fill, counted apart."""
    sql = "select fill, (select sum(requests) from bands where scale = 'fill') from requests"
    rows = query(tmp_path, sql, assistant("m1", model="claude-unpriced", input=900_000))
    [page] = (tmp_path / "data").glob("runs/*/report.html")
    assert (rows, 'id="fill-unknown">1<' in page.read_text("utf-8")) == ([(None, 0)], True)


# The times of the requests of each of the agents `a` and `b`.
AGENTS_AT = ("10:01", "10:03")


def active_hours(tmp_path: Path) -> list[tuple]:
    """Sum the active hours of requests at 10:00, 10:01 and 10:03 in `a` and `b`, and 10:20."""
    agents = [
        (f"-r-app/s/subagents/agent-{a}.jsonl", [assistant(a + at, at=at) for at in AGENTS_AT])
        for a in "ab"
    ]
    connection = stored(tmp_path, (MAIN, [assistant("m1"), assistant("m2", at="10:20")]), *agents)
    return store.breakdown(connection, "model").select("active_hours * 60").fetchall()


def test_active_time_account(tmp_path: Path) -> None:
    """Requests at 10:00, at 10:01 and 10:03 in the agents `a` and `b`, and 10:20: 3 minutes."""
    assert active_hours(tmp_path) == [(pytest.approx(3),)]


def test_active_time_per_thread(tmp_path: Path) -> None:
    """Rejected: 4 minutes, the sum of each thread's pauses of at most five minutes."""
    assert active_hours(tmp_path) != [(pytest.approx(4),)]


# An allowance of `seven_day` of $100, then requests at estimated shares of 0, 45, 72, 91 and 99%.
BANDED = [
    spending("a", 100, "2026-11-21T10:00"),
    refusal("u1", "seven_day", "2026-11-21T20:00", "2026-11-22T08:00"),
    *(spending(f"m{i}", usd, f"2026-11-23T1{i}:00") for i, usd in enumerate((45, 27, 19, 8, 1))),
]


def test_band_at_or_above(tmp_path: Path) -> None:
    """Shares of 45%, 72%, 91% and 99%: the band of 50% holds three, of 90% two, of 99% one."""
    sql = "select floor, requests from bands where scale = 'seven_day' and floor in (50, 90, 99) "
    assert query(tmp_path, sql + "order by floor", *BANDED) == [(50, 3), (90, 2), (99, 1)]


def test_band_filter(tmp_path: Path) -> None:
    """A share of `seven_day` of at least 90% keeps the requests at 91% and 99%, $8 and $1."""
    connection = stored(tmp_path, (MAIN, BANDED))
    ranges = {"seven_day_share": (0.9, None)}
    kept = [
        store.breakdown(connection, "model", ranges=ranges),
        store.breakdown(connection, "project", grain="day", ranges=ranges),
    ]
    rows = [relation.select("requests, spend").fetchall() for relation in kept]
    assert rows == [[(2, pytest.approx(9))]] * 2


def languages(tmp_path: Path, *records: dict) -> list[tuple]:
    """Give the language of each request of a thread, in order."""
    return query(tmp_path, "select message_id, language from requests order by time", *records)


def test_language_last_file(tmp_path: Path) -> None:
    """A first response reading `src/a.py`, a second running a command: `none`, then `Python`."""
    read = assistant("m1", use("Read", "t1", file_path="src/a.py"))
    command = assistant("m2", use("Bash", "t2", command="ls"), at="10:02")
    rows = languages(tmp_path, read, result("t1", at="10:01"), command, assistant("m3", at="10:03"))
    assert rows == [("m1", "none"), ("m2", "Python"), ("m3", "Python")]


def test_language_unlisted(tmp_path: Path) -> None:
    """After `src/a.py`, a call names `uv.lock`: the language stays `Python`."""
    read = assistant("m1", use("Read", "t1", file_path="src/a.py"))
    lock = assistant("m2", use("Read", "t2", file_path="uv.lock"), at="10:02")
    assert languages(tmp_path, read, lock, assistant("m3", at="10:04"))[-1] == ("m3", "Python")


def test_rewrite_after_pause(tmp_path: Path) -> None:
    """Input grown by 1,000, 51,000 written for 5 minutes, 6 minutes after the last: 50,000."""
    first = assistant("m1", input=0, write_5m=100_000)
    second = assistant("m2", input=0, write_5m=51_000, read=50_000, at="10:06")
    assert query(tmp_path, "select rewrite from rewrites", first, second) == [(50_000,)]


def test_replay_lifetime(tmp_path: Path) -> None:
    """Totals of 100,000, 101,000 and 102,000 tokens, 2 then 30 minutes apart, replayed."""
    rows = query(tmp_path, "select replay_5m, replay_1h from replays", *THREAD)
    assert rows == [(pytest.approx(FIVE), pytest.approx(HOUR))]


def test_saving_lifetime(tmp_path: Path) -> None:
    """The actual cache spend less the cheaper replay, never below zero."""
    agent = [assistant("a", input=0, read=100_000, agentId="a1")]
    connection = stored(tmp_path, (MAIN, THREAD), ("-r-app/s/subagents/agent-a1.jsonl", agent))
    actual, agent_actual = (100_000 + 101_000 + 102_000) * 8 / 1e6, 100_000 * 0.20 / 1e6
    replays = (FIVE + 100_000 * 5 / 1e6, HOUR + 100_000 * 8 / 1e6)
    rows = connection.sql("select scope, saving from savings where rule = 'lifetime'").fetchall()
    assert dict(rows) == {
        "main": pytest.approx(actual - min(FIVE, HOUR)),
        "agent": 0,
        "all": pytest.approx(actual + agent_actual - min(replays)),
    }


def test_session_length_filter(tmp_path: Path) -> None:
    """Sessions of $1 and $60: the filter "more than $50" keeps the second's requests alone."""
    small = [assistant("a", session="s1", input=0, output=50_000)]
    large = [assistant(f"b{i}", session="s2", input=0, output=1_500_000) for i in range(2)]
    connection = stored(tmp_path, ("-r-app/s1.jsonl", small), ("-r-app/s2.jsonl", large))
    kept = store.breakdown(connection, "model", ranges={"spend": (50, None)})
    assert kept.select("model, requests, spend").fetchall() == [
        ("claude-opus-5-5", 2, pytest.approx(60))
    ]


def test_pause_equal_to_lifetime(tmp_path: Path) -> None:
    """Two requests 5 minutes apart: no rewrite, and the 5-minute replay reads, as within it.

    docs/concepts.md places a pause shorter or longer than a lifetime; docs/differences.md, one
    equal to it.
    """
    first = assistant("m1", input=0, output=0, write_5m=100_000)
    second = assistant("m2", input=0, output=0, write_5m=1_000, read=100_000, at="10:05")
    sql = "select (select count(*) from rewrites), replay_5m from replays"
    replay = (100_000 * 5 + 1_000 * 5 + 100_000 * 0.20) / 1e6
    assert query(tmp_path, sql, first, second) == [(0, pytest.approx(replay))]


def test_no_text(tmp_path: Path) -> None:
    """No string column of the tables holds a prompt, file, command, output or model text."""
    sentinel = "sentinel-7f3a"
    blocks = [{"type": "thinking", "thinking": sentinel}, {"type": "text", "text": sentinel}]
    calls = [use("Bash", "t1", command=f"ls {sentinel}"), use("mcp__x__find", "t2", query=sentinel)]
    outputs = [
        {"type": "tool_result", "tool_use_id": tool, "content": sentinel} for tool in ("t1", "t2")
    ]
    prompt = {"type": "user", "sessionId": "s", "message": {"role": "user", "content": sentinel}}
    output = {"type": "user", "sessionId": "s", "message": {"content": outputs}}
    # A refusal with the sentinel in its text and its state, and a kind that is no label.
    refused = refusal("u1", "seven_day", "10:01", "10:30") | {"apiError": sentinel}
    refused["message"]["content"] = blocks
    refused["quotaLimits"] |= {
        "overageStatus": sentinel,
        "overageDisabledReason": sentinel,
        "upgradePaths": [sentinel],
    }
    records = [
        prompt,
        assistant("m1", *blocks, *calls),
        output | {"toolUseResult": {"o": sentinel}},
        refused,
        refusal("u2", sentinel, "10:02", "10:30"),
    ]
    write(tmp_path / "claude", MAIN, *records)
    collect(tmp_path / "claude", tmp_path / "data")
    tables = [pq.read_table(path) for path in (tmp_path / "data").glob("runs/*/*.parquet")]
    texts = [
        value
        for table in tables
        for column in table.itercolumns()
        if pa.types.is_string(column.type)
        for value in column.to_pylist()
    ]
    assert {"ls", "seven_day"} <= set(texts)
    assert [text for text in texts if sentinel in (text or "")] == []

"""The report: its figures read by id from the page that a run writes."""

from html.parser import HTMLParser
from statistics import median
from typing import TYPE_CHECKING

import pytest

from claude_analytics import store
from tests.claude import assistant, collect, refusal, spending, write

if TYPE_CHECKING:
    from pathlib import Path

# The prices of claude-opus-5-5 per million tokens: uncached input, cache writes for 5 minutes and
# 1 hour, reads and output.
INPUT, WRITE_5M, WRITE_1H, READ, OUTPUT = 4, 5, 8, 0.20, 20
MEASURES = ("requests", "spend", "active-hours", "sessions")


class Figures(HTMLParser):
    """The text of each element of a page that has an id."""

    def __init__(self, page: str) -> None:
        """Read a page."""
        super().__init__()
        self.texts: dict[str, str] = {}
        self.ident: str | None = None
        self.feed(page)

    def handle_starttag(self, _tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Note the id of the element that begins."""
        self.ident = dict(attrs).get("id")

    def handle_data(self, data: str) -> None:
        """Keep the text of an element that has an id."""
        if self.ident:
            self.texts[self.ident] = self.texts.get(self.ident, "") + data


def figures(tmp_path: Path, *transcripts: tuple[str, list[dict]]) -> dict[str, str]:
    """Make a run of the transcripts, and read its report's figures."""
    for relative, records in transcripts:
        write(tmp_path / "claude", relative, *records)
    collect(tmp_path / "claude", tmp_path / "data")
    [page] = (tmp_path / "data").glob("runs/*/report.html")
    return Figures(page.read_text("utf-8")).texts


def dollars(text: str) -> float:
    """Read an amount of dollars as the report writes it."""
    return float(text.removeprefix("$").replace(",", ""))


def test_report_figures(tmp_path: Path) -> None:
    """Total spend, unknown outputs, what they leave out and a lifetime saving, read by id."""
    totals = (100_000, 101_000, 102_000)
    thread = [
        assistant(f"m{i}", input=0, output=0, write_1h=total, at=at)
        for i, (total, at) in enumerate(zip(totals, ("10:00", "10:02", "10:32"), strict=True))
    ]
    unfinished = [
        assistant("k1", input=0, output=50_000, agentId="a1", at="09:59"),
        assistant("u1", input=0, read=1_000, stop=None, output=8, agentId="a1"),
    ]
    agent = ("-r-app/s/subagents/agent-a1.jsonl", unfinished)
    texts = figures(tmp_path, ("-r-app/s.jsonl", thread), agent)
    actual = sum(totals) * WRITE_1H / 1e6
    hour = ((100_000 + 1_000 + 1_000) * WRITE_1H + (100_000 + 101_000) * READ) / 1e6
    five = ((100_000 + 1_000 + 102_000) * WRITE_5M + 100_000 * READ) / 1e6
    total = actual + (1_000 * READ + 50_000 * OUTPUT) / 1e6
    assert dollars(texts["total-spend"]) == pytest.approx(total, abs=0.005)
    assert texts["unknown-outputs"] == "1"
    # u1's output at the mean of its model's known outputs, 0, 0, 0 and 50,000 tokens.
    assert dollars(texts["unknown-left-out"]) == pytest.approx(50_000 / 4 * OUTPUT / 1e6)
    saving = actual - min(hour, five)
    assert dollars(texts["saving-lifetime-main"]) == pytest.approx(saving, abs=0.005)


def test_spend_unknown_model(tmp_path: Path) -> None:
    """A request on a model without a price: spend unknown, and the report names the model."""
    texts = figures(tmp_path, ("-r-app/s.jsonl", [assistant("m1", model="claude-unpriced")]))
    assert (texts["total-spend"], texts["unpriced-models"]) == ("unknown", "claude-unpriced")


def test_report_limits(tmp_path: Path) -> None:
    """Two weekly hits and a five-hour one: hits, hours, extra usage, allowances and bands."""
    # The second weekly cycle's requests at 10:00, 10:04 and so on, at shares of 0% to 105%.
    week = [
        spending(f"w{i}", usd, f"2026-11-20T10:{i * 4:02d}")
        for i, usd in enumerate((50, 45, 5, 5, 5))
    ]
    records = [
        spending("v", 90, "2026-11-10T10:00"),
        refusal("u1", "seven_day", "2026-11-14T20:00", "2026-11-15T08:00"),
        *week,
        refusal("u2", "seven_day", "2026-11-21T22:00", "2026-11-22T08:00"),
        spending("f", 40, "10:00"),
        refusal("u3", "five_hour", "12:00", "15:00"),
    ]
    full = assistant("x", session="t", read=950_000, at="14:00", stop=None)  # output unknown
    texts = figures(tmp_path, ("-r-app/s.jsonl", records), ("-r-app/t.jsonl", [full]))
    blocked = 12 + 10 + 3  # hours from each first refusal to its reset
    weekly = median((90, 50 + 45 + 5 + 5 + 5))  # what each weekly cycle spent before its hit
    full_spend = (2 * INPUT + 950_000 * READ) / 1e6
    tiles = ("hits", "time-blocked", "extra-usage", "allowance-five_hour", "allowance-seven_day")
    expected = ["3", f"{blocked:.1f}", "off", "$40.00", f"${weekly:,.2f}"]
    assert [texts[ident] for ident in tiles] == expected
    # At or above 90% of $100: the last three weekly requests, 4 minutes apart.
    assert [texts[f"band-seven_day-90-{m}"] for m in MEASURES] == ["3", "$15.00", "0.2", "1"]
    filled = ["1", f"at least ${full_spend:.2f}", "0.0", "1"]
    assert [texts[f"band-fill-90-{m}"] for m in MEASURES] == filled


def test_allowance_none(tmp_path: Path) -> None:
    """Requests and no refusal of `five_hour`: no cycle, allowance or share of it, as reported."""
    refused = refusal("u1", "seven_day", "10:01", "2026-11-26T08:00")
    texts = figures(tmp_path, ("-r-app/s.jsonl", [assistant("m1"), refused]))
    sql = "select (select count(*) from cycles where kind = 'five_hour'), count(five_hour_share), "
    sql += "(select count(*) from allowances where kind = 'five_hour') from requests"
    rows = store.connect(tmp_path / "data").sql(sql).fetchall()
    note = "no hit of five_hour: no cycle, allowance or estimated share"
    assert (rows, texts["allowance-five_hour"], texts["allowance-five_hour-note"]) == (
        [(0, 0, 0)],
        "none",
        note,
    )


def test_limit_extra_usage_off(tmp_path: Path) -> None:
    """Refusals that all state extra usage off for `org_level_disabled`: the report says so."""
    refused = [refusal(f"u{i}", "seven_day", f"10:0{i + 1}", "2026-11-26T08:00") for i in range(2)]
    texts = figures(tmp_path, ("-r-app/s.jsonl", [assistant("m1"), *refused]))
    note = "every refusal stated it off, for org_level_disabled"
    assert (texts["extra-usage"], texts["extra-usage-note"]) == ("off", note)


def test_limit_extra_usage_on(tmp_path: Path) -> None:
    """A refusal that states extra usage on: the report says so, and not which requests used it."""
    on = refusal("u1", "seven_day", "10:01", "2026-11-26T08:00")
    on["quotaLimits"]["isUsingOverage"] = True
    off = refusal("u2", "seven_day", "10:02", "2026-11-26T08:00")
    texts = figures(tmp_path, ("-r-app/s.jsonl", [assistant("m1"), on, off]))
    note = "1 of 2 refusals stated it on; the transcripts do not show which requests ran on it"
    assert (texts["extra-usage"], texts["extra-usage-note"]) == ("on", note)

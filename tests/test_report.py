"""The report: its figures read by id from the page that a run writes."""

from html.parser import HTMLParser
from typing import TYPE_CHECKING

import pytest

from tests.claude import assistant, collect, write

if TYPE_CHECKING:
    from pathlib import Path

# The prices of claude-opus-5-5 per million tokens: cache writes for 5 minutes and 1 hour, reads
# and output.
WRITE_5M, WRITE_1H, READ, OUTPUT = 5, 8, 0.20, 20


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

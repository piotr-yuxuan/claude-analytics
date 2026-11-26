"""Context windows: the most tokens a request may hold on a model, from context_windows.toml."""

import tomllib
from datetime import date
from importlib import resources
from typing import NamedTuple


class ContextWindow(NamedTuple):
    """The most tokens that one request may hold on one model, its input and response together."""

    model: str
    tokens: int
    source: str
    read_on: date


def context_windows() -> list[ContextWindow]:
    """Read the context windows of context_windows.toml, a table per model with source and date."""
    text = resources.files(__package__).joinpath("context_windows.toml").read_text("utf-8")
    return [
        ContextWindow(
            model,
            int(table["tokens"]),
            str(table["source"]),
            date.fromisoformat(str(table["read_on"])),
        )
        for model, table in tomllib.loads(text).items()
    ]

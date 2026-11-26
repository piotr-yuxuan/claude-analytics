"""List prices: what a million tokens of each kind cost on a model, from prices.toml."""

import tomllib
from datetime import date
from importlib import resources
from typing import NamedTuple

KINDS = ("input", "write_5m", "write_1h", "read", "output")


class Price(NamedTuple):
    """What a million tokens of each kind cost on one model at standard speed, in US dollars."""

    model: str
    input_price: float
    write_5m_price: float
    write_1h_price: float
    read_price: float
    output_price: float
    source: str
    read_on: date


def price_list() -> list[Price]:
    """Read the prices of prices.toml, a table per model with its five prices, source and date."""
    text = resources.files(__package__).joinpath("prices.toml").read_text(encoding="utf-8")
    return [
        Price(
            model,
            *(float(table[kind]) for kind in KINDS),
            str(table["source"]),
            date.fromisoformat(str(table["read_on"])),
        )
        for model, table in tomllib.loads(text).items()
    ]

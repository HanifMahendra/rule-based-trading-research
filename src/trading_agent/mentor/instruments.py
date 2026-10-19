"""Per-instrument parameters of the mentor backtester (spec R-E9, R-E10)."""

from __future__ import annotations

import math
from dataclasses import dataclass

DEFAULT_PRICE_EPSILON = 1e-6
"""Owner decision (SQ-25): absolute tolerance, in price units, for float price comparisons."""


@dataclass(frozen=True)
class InstrumentSpec:
    """``tick_size`` is the instrument's price increment in the data source's price units."""

    symbol: str
    tick_size: float
    price_epsilon: float = DEFAULT_PRICE_EPSILON

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise ValueError("symbol must be non-empty")
        if not (math.isfinite(self.tick_size) and self.tick_size > 0):
            raise ValueError("tick_size must be finite and positive")
        # An epsilon of half a tick or more would let two different prices compare equal.
        if not 0 < self.price_epsilon < self.tick_size / 2:
            raise ValueError("price_epsilon must be positive and below half a tick")


XAUUSD_HISTDATA = InstrumentSpec(symbol="XAUUSD", tick_size=0.001)
"""XAUUSD from HistData.com M1 bid (SQ-27, 2026-10-19). Evidence from all 3,963,744 OHLC values
(990,936 raw M1 rows, 2024-01 to 2026-10-16): every price is a multiple of 0.001 (three
decimals) and the smallest difference between distinct prices is 0.001. Most prices end in 5 or
8 in the third decimal, so the effective quote step is often 0.01; the fill-through variant is
therefore set in price units (``fill_through`` 0.01, owner decision 2026-10-20)."""

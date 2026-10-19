"""Candle arrays shared by every detector (spec R-T2, R-D8, R-DT1, R-DT2).

Detectors work on positional indices. Candle ``i`` opens at ``open_time[i]`` and is knowable at
``close_time[i]``; an event confirmed by candle ``j`` is knowable at ``close_time[j]``.

``segment`` groups rows without an unexpected data hole between them (R-DT1): patterns never
span two segments. ``usable`` marks candles that may take part in a pattern; for 1H/4H it is the
completeness flag (R-D8), for 5M every validated bar is usable.

``mirror`` negates prices and swaps highs and lows, so a short setup is the long logic applied
to the mirrored candles (R-DT2); ``price`` converts a mirrored price back.

``hole_low``/``hole_high`` describe the hole before a row that starts a new segment: the lowest
and highest price the missing bars can have reached, when known (R-D1f); NaN means unknown.
Only liquidity expiry uses them (R-DT3).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from trading_agent.mentor.data.loader import ValidatedBars
from trading_agent.mentor.data.resample import HtfBars
from trading_agent.mentor.data.sessions import open_mask

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]
BoolArray = NDArray[np.bool_]


@dataclass(frozen=True, eq=False)
class Candles:
    open: FloatArray
    high: FloatArray
    low: FloatArray
    close: FloatArray
    open_time: pd.DatetimeIndex
    bar: pd.Timedelta
    segment: IntArray
    usable: BoolArray
    mirrored: bool = False
    hole_low: FloatArray = field(default_factory=lambda: np.zeros(0))
    hole_high: FloatArray = field(default_factory=lambda: np.zeros(0))

    def __post_init__(self) -> None:
        n = len(self.open_time)
        for name in ("hole_low", "hole_high"):
            if len(getattr(self, name)) == 0 and n:
                object.__setattr__(self, name, np.full(n, np.nan))
        arrays = (
            self.open, self.high, self.low, self.close, self.segment, self.usable,
            self.hole_low, self.hole_high,
        )
        if any(len(a) != n for a in arrays):
            raise ValueError("Candle arrays must have equal lengths")
        if self.open_time.tz is None or not self.open_time.is_monotonic_increasing:
            raise ValueError("open_time must be timezone-aware and increasing")

    def __len__(self) -> int:
        return len(self.open_time)

    @cached_property
    def close_time(self) -> pd.DatetimeIndex:
        return self.open_time + self.bar

    def same_segment(self, first: int, last: int) -> bool:
        return bool(self.segment[first] == self.segment[last])

    def price(self, value: float) -> float:
        """Convert a price of these candles back to the instrument's price."""
        return -value if self.mirrored else value

    def mirror(self) -> Candles:
        return Candles(
            open=-self.open,
            high=-self.low,
            low=-self.high,
            close=-self.close,
            open_time=self.open_time,
            bar=self.bar,
            segment=self.segment,
            usable=self.usable,
            mirrored=not self.mirrored,
            hole_low=-self.hole_high,
            hole_high=-self.hole_low,
        )

    def head(self, count: int) -> Candles:
        """The first ``count`` candles: the data known at ``close_time[count - 1]``."""
        return Candles(
            open=self.open[:count],
            high=self.high[:count],
            low=self.low[:count],
            close=self.close[:count],
            open_time=self.open_time[:count],
            bar=self.bar,
            segment=self.segment[:count],
            usable=self.usable[:count],
            mirrored=self.mirrored,
            hole_low=self.hole_low[:count],
            hole_high=self.hole_high[:count],
        )


def _prices(frame: pd.DataFrame, column: str) -> FloatArray:
    return np.asarray(frame[column].to_numpy(), dtype=np.float64)


def candles_from_bars(bars: ValidatedBars, slot_bounds: pd.DataFrame | None = None) -> Candles:
    """5M (or other) validated bars; an unexpected gap starts a new segment.

    ``slot_bounds`` (columns ``slot``, ``possible_low``, ``possible_high``) bounds the prices of
    excluded slots; a hole whose missing open bars are all bounded gets ``hole_low/high``.
    """
    frame = bars.frame
    times = pd.DatetimeIndex(frame["timestamp"])
    hole_ends = {gap.end: gap for gap in bars.report.unexpected_gaps}
    breaks = np.fromiter((ts in hole_ends for ts in times), dtype=bool, count=len(times))
    hole_low = np.full(len(times), np.nan)
    hole_high = np.full(len(times), np.nan)
    if slot_bounds is not None and len(slot_bounds):
        bounds = slot_bounds.set_index(pd.DatetimeIndex(slot_bounds["slot"]))
        for row in np.flatnonzero(breaks):
            gap = hole_ends[times[int(row)]]
            slots = pd.date_range(gap.start, gap.end, freq=bars.bar, inclusive="left")
            missing = slots[open_mask(bars.calendar, slots)]
            if len(missing) and missing.isin(bounds.index).all():
                hole_low[row] = float(bounds.loc[missing, "possible_low"].min())
                hole_high[row] = float(bounds.loc[missing, "possible_high"].max())
    return Candles(
        open=_prices(frame, "open"),
        high=_prices(frame, "high"),
        low=_prices(frame, "low"),
        close=_prices(frame, "close"),
        open_time=times,
        bar=bars.bar,
        segment=np.cumsum(breaks).astype(np.int64),
        usable=np.ones(len(times), dtype=bool),
        hole_low=hole_low,
        hole_high=hole_high,
    )


def candles_from_htf(htf: HtfBars) -> Candles:
    """1H/4H candles; a missing bucket between two rows starts a new segment."""
    frame = htf.frame
    times = pd.DatetimeIndex(frame["open_time"])
    missing = pd.DatetimeIndex(list(htf.missing_buckets)) if htf.missing_buckets else None
    breaks = np.zeros(len(times), dtype=bool)
    if missing is not None and len(times) > 1:
        # Row i starts a new segment if a missing bucket lies strictly between rows i-1 and i.
        positions = times.searchsorted(missing)
        breaks[np.unique(positions[(positions > 0) & (positions < len(times))])] = True
    return Candles(
        open=_prices(frame, "open"),
        high=_prices(frame, "high"),
        low=_prices(frame, "low"),
        close=_prices(frame, "close"),
        open_time=times,
        bar=pd.Timedelta(htf.timeframe.duration),
        segment=np.cumsum(breaks).astype(np.int64),
        usable=np.asarray(frame["complete"].to_numpy(), dtype=bool),
    )

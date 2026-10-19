"""Vectorized market-session lookups and WIB display helpers."""

from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from trading_agent.market_data.calendars import MarketCalendar, WeeklyOtcCalendar

WIB = "Asia/Jakarta"


def open_mask(calendar: MarketCalendar, instants: pd.DatetimeIndex) -> NDArray[np.bool_]:
    """``calendar.is_open`` for every instant, evaluated once per UTC hour where that is exact.

    Every ``WeeklyOtcCalendar`` schedule edge falls on a whole New York hour, and New York
    offsets are whole hours, so all instants inside one UTC hour share the same state.
    """
    if instants.tz is None:
        raise ValueError("Session instants must be timezone-aware")
    if len(instants) == 0:
        return np.zeros(0, dtype=bool)
    if not isinstance(calendar, WeeklyOtcCalendar):
        return np.fromiter((calendar.is_open(t) for t in instants), dtype=bool, count=len(instants))
    hours = instants.tz_convert("UTC").floor("h")
    unique = hours.unique()
    states = np.fromiter((calendar.is_open(h) for h in unique), dtype=bool, count=len(unique))
    return states[unique.get_indexer(hours)]


def to_wib(timestamps: pd.Series) -> pd.Series:
    """Display conversion of timezone-aware timestamps to WIB (UTC+7); storage stays UTC."""
    if not isinstance(timestamps.dtype, pd.DatetimeTZDtype):
        raise ValueError("WIB display needs timezone-aware timestamps")
    converted: pd.Series = timestamps.dt.tz_convert(WIB)
    return converted

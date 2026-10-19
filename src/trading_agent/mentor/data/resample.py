"""1H/4H candles resampled from validated 5M bars (spec R-D2, R-D7, R-D7a, R-D8, R-D9).

Candles are aligned to a session anchor in wall-clock time of the grid timezone (TradingView
forex/metals: 17:00 America/New_York), so the UTC grid moves with daylight saving time.
A candle is complete only if it holds every 5M bar the market calendar expects in it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd

from trading_agent.market_data.calendars import Timeframe
from trading_agent.mentor.data.loader import (
    BAR,
    PRICE_COLUMNS,
    Bars5m,
    DataLoadError,
    parse_numeric,
    parse_timestamps,
)
from trading_agent.mentor.data.sessions import open_mask

HTF_COLUMNS = (
    "open_time",
    "close_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "bar_count",
    "expected_bar_count",
    "complete",
)


@dataclass(frozen=True)
class SessionGrid:
    """Wall-clock anchor of the candle grid; candles start at ``anchor + k * period``."""

    anchor: time = time(17, 0)
    timezone: str = "America/New_York"

    def __post_init__(self) -> None:
        if self.anchor.minute % 5 or self.anchor.second or self.anchor.microsecond:
            raise ValueError("The grid anchor must lie on the 5-minute grid")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown grid timezone {self.timezone!r}") from exc


@dataclass(frozen=True)
class HtfBars:
    """Resampled candles; ``close_time`` is when a candle becomes visible to 5M logic."""

    timeframe: Timeframe
    grid: SessionGrid
    calendar: str
    frame: pd.DataFrame
    missing_buckets: tuple[pd.Timestamp, ...] = field(default=())


def bucket_starts(
    instants: pd.DatetimeIndex, timeframe: Timeframe, grid: SessionGrid
) -> pd.DatetimeIndex:
    """UTC open time of the candle containing each 5M bar open time."""
    local = instants.tz_convert(grid.timezone)
    minutes = np.asarray(local.hour * 60 + local.minute)
    anchor = grid.anchor.hour * 60 + grid.anchor.minute
    period = int(timeframe.duration.total_seconds()) // 60
    offset = (minutes - anchor) % period
    return pd.DatetimeIndex(instants.tz_convert("UTC") - pd.to_timedelta(offset, unit="min"))


def resample(bars: Bars5m, timeframe: Timeframe, *, grid: SessionGrid | None = None) -> HtfBars:
    if timeframe not in (Timeframe.H1, Timeframe.H4):
        raise ValueError("Only 1h or 4h candles are resampled from 5M bars")
    if bars.bar != BAR:
        raise ValueError("Higher-timeframe candles are resampled from 5M bars only")
    grid = grid or SessionGrid()
    period = pd.Timedelta(timeframe.duration)
    frame = bars.frame
    starts = bucket_starts(pd.DatetimeIndex(frame["timestamp"]), timeframe, grid)
    buckets = starts.unique()
    if not buckets.is_monotonic_increasing or (buckets[1:] - buckets[:-1] < period).any():
        # Only possible if a daylight-saving change falls inside an open session.
        raise DataLoadError("Resampled candles overlap; the grid is inconsistent with the data")

    candles = (
        frame.assign(open_time=starts)
        .groupby("open_time", sort=True)
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
            bar_count=("open", "size"),
        )
    )
    slots = pd.date_range(buckets[0], buckets[-1] + period, freq=BAR, inclusive="left")
    open_slots = slots[open_mask(bars.calendar, slots)]
    slot_buckets = bucket_starts(open_slots, timeframe, grid)
    expected = pd.Series(1, index=slot_buckets).groupby(level=0).size()
    candles["expected_bar_count"] = expected.reindex(candles.index, fill_value=0).astype(int)
    if (candles["bar_count"] > candles["expected_bar_count"]).any():
        raise DataLoadError("A candle holds more bars than the calendar expects")
    candles["complete"] = (candles["bar_count"] == candles["expected_bar_count"]) & (
        candles["expected_bar_count"] > 0
    )
    candles = candles.reset_index()
    candles["close_time"] = candles["open_time"] + period
    missing = expected.index.difference(pd.DatetimeIndex(candles["open_time"]))
    return HtfBars(
        timeframe=timeframe,
        grid=grid,
        calendar=bars.calendar.name,
        frame=candles.loc[:, list(HTF_COLUMNS)],
        missing_buckets=tuple(pd.Timestamp(ts) for ts in missing),
    )


@dataclass(frozen=True)
class ReferenceCandle:
    open_time: pd.Timestamp
    reference: tuple[float, float, float, float]
    resampled: tuple[float, float, float, float] | None
    complete: bool | None
    max_abs_diff: float | None
    within_tolerance: bool

    @property
    def found(self) -> bool:
        return self.resampled is not None


@dataclass(frozen=True)
class ReferenceComparison:
    timeframe: Timeframe
    tolerance: float
    rows: tuple[ReferenceCandle, ...]

    @property
    def all_within_tolerance(self) -> bool:
        return all(row.within_tolerance for row in self.rows)


def compare_with_reference(
    htf: HtfBars,
    reference: pd.DataFrame,
    *,
    reference_timezone: str,
    tolerance: float,
    timestamp_format: str | None = None,
) -> ReferenceComparison:
    """Compare resampled candles with OHLC values copied from a chart (spec R-D7a).

    Reference timestamps are candle open times in ``reference_timezone`` (the chart's display
    timezone). Different data feeds differ slightly in price, so ``tolerance`` is explicit.
    """
    if not tolerance > 0:
        raise ValueError("tolerance must be positive")
    work = reference.copy()
    work.columns = [str(column).strip().lower() for column in work.columns]
    missing = [c for c in ("timestamp", *PRICE_COLUMNS) if c not in work.columns]
    if missing:
        raise DataLoadError(f"Missing reference columns: {', '.join(missing)}")
    times = parse_timestamps(work["timestamp"], reference_timezone, timestamp_format)
    prices = np.column_stack([parse_numeric(work[c], c).to_numpy() for c in PRICE_COLUMNS])
    candles = htf.frame.set_index("open_time")

    rows: list[ReferenceCandle] = []
    for open_time, values in zip(times, prices, strict=True):
        ref = (float(values[0]), float(values[1]), float(values[2]), float(values[3]))
        if open_time not in candles.index:
            rows.append(ReferenceCandle(pd.Timestamp(open_time), ref, None, None, None, False))
            continue
        candle = candles.loc[open_time]
        ours = tuple(float(candle[c]) for c in PRICE_COLUMNS)
        diff = max(abs(a - b) for a, b in zip(ours, ref, strict=True))
        rows.append(
            ReferenceCandle(
                open_time=pd.Timestamp(open_time),
                reference=ref,
                resampled=(ours[0], ours[1], ours[2], ours[3]),
                complete=bool(candle["complete"]),
                max_abs_diff=diff,
                within_tolerance=diff <= tolerance,
            )
        )
    return ReferenceComparison(htf.timeframe, tolerance, tuple(rows))

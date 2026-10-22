"""Fail-closed loader for one instrument's OHLCV bars (spec R-D1 to R-D6).

The research input is a 5M CSV; the same validation also checks 1M source bars before they
are aggregated (``histdata.py``). Timestamps are bar open times, stored in UTC; WIB is a
display concern only. Gaps are reported and classified against the market calendar, never
filled.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd

from trading_agent.market_data.calendars import MarketCalendar
from trading_agent.mentor.data.sessions import open_mask

BAR_FREQ = "5min"
BAR = pd.Timedelta(5, unit="min")  # BAR_FREQ
_MINUTE = pd.Timedelta(1, unit="min")
_HOUR = pd.Timedelta(1, unit="h")
_ZERO = pd.Timedelta(0)
REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close", "volume")
PRICE_COLUMNS = ("open", "high", "low", "close")
_OFFSET = re.compile(r"(?:Z|[+-]\d{2}:?\d{2})$")
_SHOWN = 5


class DataLoadError(ValueError):
    pass


@dataclass(frozen=True)
class Gap:
    """Missing bars between two loaded bars, as ``[start, end)`` bar open times in UTC."""

    start: pd.Timestamp
    end: pd.Timestamp
    missing_bars: int
    missing_open_bars: int

    @property
    def expected(self) -> bool:
        """True when the calendar is closed for every missing bar (weekend, break, holiday)."""
        return self.missing_open_bars == 0


@dataclass(frozen=True)
class LoadReport:
    source: str
    source_timezone: str
    calendar: str
    rows_read: int
    rows_loaded: int
    first_open: pd.Timestamp
    last_open: pd.Timestamp
    ignored_columns: tuple[str, ...]
    exact_duplicates_removed: tuple[pd.Timestamp, ...]
    closed_session_flat_bars_dropped: int
    """Flat zero-volume bars inside calendar-closed windows, dropped (R-D5a)."""
    flat_zero_volume_bars: int
    """Flat zero-volume bars inside open sessions, kept."""
    gaps: tuple[Gap, ...]

    @property
    def unexpected_gaps(self) -> tuple[Gap, ...]:
        return tuple(gap for gap in self.gaps if not gap.expected)


@dataclass(frozen=True)
class ValidatedBars:
    """Validated bars: ``timestamp`` (UTC open time), open, high, low, close, volume.

    ``calendar`` is the calendar the bars were validated against; resampling reuses it.
    ``bar`` is the bar length (5 minutes for the research input).
    """

    frame: pd.DataFrame
    report: LoadReport
    calendar: MarketCalendar
    bar: pd.Timedelta = BAR


Bars5m = ValidatedBars


def load_5m_csv(
    path: Path,
    *,
    source_timezone: str,
    calendar: MarketCalendar,
    timestamp_format: str | None = None,
) -> Bars5m:
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    return validate_5m_frame(
        raw,
        source_timezone=source_timezone,
        calendar=calendar,
        timestamp_format=timestamp_format,
        source=str(path),
    )


def validate_5m_frame(
    raw: pd.DataFrame,
    *,
    source_timezone: str,
    calendar: MarketCalendar,
    timestamp_format: str | None = None,
    source: str = "<frame>",
) -> Bars5m:
    return validate_bars(
        raw,
        bar=BAR,
        source_timezone=source_timezone,
        calendar=calendar,
        timestamp_format=timestamp_format,
        source=source,
    )


def validate_bars(
    raw: pd.DataFrame,
    *,
    bar: pd.Timedelta,
    source_timezone: str,
    calendar: MarketCalendar,
    timestamp_format: str | None = None,
    source: str = "<frame>",
) -> ValidatedBars:
    if bar <= _ZERO or _HOUR % bar != _ZERO:
        raise ValueError("The bar length must divide one hour")
    try:
        ZoneInfo(source_timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise DataLoadError(f"Unknown source timezone {source_timezone!r}") from exc

    work = raw.copy()
    work.columns = [str(column).strip().lower() for column in work.columns]
    if work.columns.duplicated().any():
        raise DataLoadError("Duplicate column names after case-insensitive matching")
    missing = [column for column in REQUIRED_COLUMNS if column not in work.columns]
    if missing:
        raise DataLoadError(f"Missing required columns: {', '.join(missing)}")
    ignored = tuple(column for column in work.columns if column not in REQUIRED_COLUMNS)
    work = work.loc[:, list(REQUIRED_COLUMNS)]
    rows_read = len(work)
    if rows_read == 0:
        raise DataLoadError("The input has no rows")

    timestamps = parse_timestamps(work["timestamp"], source_timezone, timestamp_format)
    frame = pd.DataFrame({"timestamp": timestamps})
    for column in (*PRICE_COLUMNS, "volume"):
        frame[column] = parse_numeric(work[column], column)
    _check_values(frame)

    off_grid = frame["timestamp"] != frame["timestamp"].dt.floor(bar)
    if off_grid.any():
        minutes = int(bar / _MINUTE)
        raise DataLoadError(
            f"Timestamps off the {minutes}-minute grid: "
            f"{_listing(frame.loc[off_grid, 'timestamp'])}"
        )
    frame, duplicates = _remove_exact_duplicates(frame)
    backwards = (frame["timestamp"].diff() <= _ZERO).to_numpy()
    if backwards.any():
        position = int(np.flatnonzero(backwards)[0])
        raise DataLoadError(
            "Timestamps must be strictly increasing; first violation after "
            f"{frame['timestamp'].iloc[position - 1].isoformat()}"
        )

    # R-D5a: flat zero-volume filler bars in closed windows are dropped and counted; a bar that
    # moves (or has volume) while the calendar says closed means the calendar is wrong.
    closed = ~open_mask(calendar, pd.DatetimeIndex(frame["timestamp"]))
    flat = _flat_zero_volume(frame)
    moving = closed & ~flat.to_numpy()
    if moving.any():
        raise DataLoadError(
            f"{int(moving.sum())} bars with price movement or volume open while {calendar.name} "
            f"is closed: {_listing(frame.loc[moving, 'timestamp'])}. The market calendar "
            "assumptions (Sunday open, daily break, holidays) probably do not match this source"
        )
    if closed.any():
        frame = frame.loc[~closed].reset_index(drop=True)
        flat = flat.loc[~closed].reset_index(drop=True)
        if frame.empty:
            raise DataLoadError("The input has no rows inside open sessions")

    report = LoadReport(
        source=source,
        source_timezone=source_timezone,
        calendar=calendar.name,
        rows_read=rows_read,
        rows_loaded=len(frame),
        first_open=pd.Timestamp(frame["timestamp"].iloc[0]),
        last_open=pd.Timestamp(frame["timestamp"].iloc[-1]),
        ignored_columns=ignored,
        exact_duplicates_removed=duplicates,
        closed_session_flat_bars_dropped=int(closed.sum()),
        flat_zero_volume_bars=int(flat.sum()),
        gaps=_gaps(frame["timestamp"], calendar, bar),
    )
    return ValidatedBars(frame=frame, report=report, calendar=calendar, bar=bar)


def parse_timestamps(
    values: pd.Series, source_timezone: str, timestamp_format: str | None
) -> pd.Series:
    if isinstance(values.dtype, pd.DatetimeTZDtype):
        converted: pd.Series = values.dt.tz_convert("UTC")
        return converted.reset_index(drop=True)
    if pd.api.types.is_datetime64_dtype(values.dtype):
        return _localize(values, source_timezone)
    text = values.astype(str).str.strip()
    if (text == "").any():
        raise DataLoadError("Empty timestamp values")
    has_offset = text.str.contains(_OFFSET)
    if has_offset.any() and not has_offset.all():
        raise DataLoadError("Timestamps mix values with and without a UTC offset")
    try:
        parsed = pd.to_datetime(
            text, format=timestamp_format or "ISO8601", utc=bool(has_offset.all())
        )
    except (ValueError, TypeError) as exc:
        raise DataLoadError(f"Unparseable timestamp: {exc}") from exc
    if has_offset.all():
        return parsed.reset_index(drop=True)
    return _localize(parsed, source_timezone)


def _localize(values: pd.Series, source_timezone: str) -> pd.Series:
    try:
        local = values.dt.tz_localize(source_timezone, ambiguous="raise", nonexistent="raise")
    # pandas raises pytz.InvalidTimeError subclasses here (not ValueError) and does not
    # re-export them; catching Exception avoids importing an undeclared dependency.
    except Exception as exc:
        raise DataLoadError(
            f"Timestamp is ambiguous or nonexistent in source timezone {source_timezone}: {exc}"
        ) from exc
    utc: pd.Series = local.dt.tz_convert("UTC")
    return utc.reset_index(drop=True)


def parse_numeric(values: pd.Series, column: str) -> pd.Series:
    if values.dtype == object:
        values = values.map(lambda v: v.strip() if isinstance(v, str) else v).replace("", np.nan)
    try:
        return pd.to_numeric(values, errors="raise").astype(float).reset_index(drop=True)
    except (ValueError, TypeError) as exc:
        raise DataLoadError(f"Column {column} has non-numeric values: {exc}") from exc


def _check_values(frame: pd.DataFrame) -> None:
    for column in (*PRICE_COLUMNS, "volume"):
        values = frame[column]
        if values.isna().any():
            raise DataLoadError(f"Column {column} has missing values")
        if not np.isfinite(values.to_numpy()).all():
            raise DataLoadError(f"Column {column} has non-finite values")
    for column in PRICE_COLUMNS:
        if (frame[column] <= 0).any():
            raise DataLoadError(f"Column {column} must be strictly positive")
    if (frame["volume"] < 0).any():
        raise DataLoadError("Column volume must be non-negative")
    bad_high = frame["high"] < frame[["open", "close"]].max(axis=1)
    if bad_high.any():
        raise DataLoadError(
            f"high below open or close at {_listing(frame.loc[bad_high, 'timestamp'])}"
        )
    bad_low = frame["low"] > frame[["open", "close"]].min(axis=1)
    if bad_low.any():
        raise DataLoadError(
            f"low above open or close at {_listing(frame.loc[bad_low, 'timestamp'])}"
        )


def _flat_zero_volume(frame: pd.DataFrame) -> pd.Series:
    flat: pd.Series = (
        (frame["open"] == frame["high"])
        & (frame["high"] == frame["low"])
        & (frame["low"] == frame["close"])
        & (frame["volume"] == 0)
    )
    return flat


def _remove_exact_duplicates(
    frame: pd.DataFrame,
) -> tuple[pd.DataFrame, tuple[pd.Timestamp, ...]]:
    repeated = frame["timestamp"].duplicated(keep=False)
    if not repeated.any():
        return frame, ()
    distinct = frame.loc[repeated].drop_duplicates()
    conflicts = distinct["timestamp"].duplicated(keep=False)
    if conflicts.any():
        raise DataLoadError(
            "Conflicting duplicate timestamps with different values: "
            f"{_listing(distinct.loc[conflicts, 'timestamp'].drop_duplicates())}"
        )
    extra = frame["timestamp"].duplicated(keep="first")
    removed = tuple(pd.Timestamp(ts) for ts in frame.loc[extra, "timestamp"])
    return frame.loc[~extra].reset_index(drop=True), removed


def _gaps(timestamps: pd.Series, calendar: MarketCalendar, bar: pd.Timedelta) -> tuple[Gap, ...]:
    steps = timestamps.diff()
    found: list[Gap] = []
    for position in np.flatnonzero((steps > bar).to_numpy()):
        end = pd.Timestamp(timestamps.iloc[position])
        start = pd.Timestamp(timestamps.iloc[position - 1]) + bar
        slots = pd.date_range(start, end, freq=bar, inclusive="left")
        found.append(
            Gap(
                start=start,
                end=end,
                missing_bars=len(slots),
                missing_open_bars=int(open_mask(calendar, slots).sum()),
            )
        )
    return tuple(found)


def _listing(timestamps: pd.Series) -> str:
    shown = ", ".join(pd.Timestamp(ts).isoformat() for ts in timestamps.iloc[:_SHOWN])
    more = len(timestamps) - _SHOWN
    return shown + (f" (+{more} more)" if more > 0 else "")

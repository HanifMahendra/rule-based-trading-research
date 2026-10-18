"""Replaceable per-asset-class market calendars and the closed-bar guard.

A bar is final only once its close instant has passed. Daily bars close at the calendar's
session close or explicit day boundary. Intraday bars are treated as closed at
``open + duration``: never earlier than the true close, so the guard is conservative when a
market halts inside a bar (for example the Friday FX close).

Calendar conventions are explicit, configurable research assumptions. FX/metals schedules,
including Christmas/New Year closures, await empirical validation against Dukascopy gap
patterns and the chosen broker's sessions.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from enum import StrEnum
from functools import lru_cache
from typing import Any, Literal, Protocol

import exchange_calendars as xcals  # type: ignore[import-untyped]
import pandas as pd

from trading_agent.market_data.models import NormalizedMarketData

NEW_YORK = "America/New_York"


class Timeframe(StrEnum):
    H1 = "1h"
    H4 = "4h"
    D1 = "1d"

    @property
    def duration(self) -> timedelta:
        return {"1h": timedelta(hours=1), "4h": timedelta(hours=4), "1d": timedelta(days=1)}[
            self.value
        ]


class DayBoundary(StrEnum):
    """Where one trading day ends; it determines daily bars and therefore PDH/PDL.

    ``NEW_YORK_1700`` labels a day by the date on which it ends (the FX convention), so the
    day labeled D spans D-1 17:00 to D 17:00 New York time. Midnight boundaries label a day by
    the date on which it starts.
    """

    UTC_MIDNIGHT = "00:00 UTC"
    NEW_YORK_1700 = "17:00 America/New_York"
    NEW_YORK_MIDNIGHT = "00:00 America/New_York"

    def interval(self, session: date) -> tuple[pd.Timestamp, pd.Timestamp]:
        """Return the UTC [start, end) instants of the day labeled ``session``."""
        if self is DayBoundary.UTC_MIDNIGHT:
            start = pd.Timestamp(session.year, session.month, session.day, tz="UTC")
            return start, start + timedelta(days=1)
        if self is DayBoundary.NEW_YORK_MIDNIGHT:
            local = pd.Timestamp(session.year, session.month, session.day, tz=NEW_YORK)
            following = session + timedelta(days=1)
            end = pd.Timestamp(following.year, following.month, following.day, tz=NEW_YORK)
            return local.tz_convert("UTC"), end.tz_convert("UTC")
        previous = session - timedelta(days=1)
        start = pd.Timestamp(previous.year, previous.month, previous.day, 17, tz=NEW_YORK)
        end = pd.Timestamp(session.year, session.month, session.day, 17, tz=NEW_YORK)
        return start.tz_convert("UTC"), end.tz_convert("UTC")


class MarketCalendar(Protocol):
    @property
    def name(self) -> str: ...

    def is_open(self, instant: pd.Timestamp) -> bool: ...

    def daily_close(self, session: date) -> pd.Timestamp:
        """UTC instant at which the daily bar labeled ``session`` becomes final.

        Raises ValueError for a label that is not a trading day on this calendar.
        """
        ...


def _utc(instant: pd.Timestamp | datetime) -> pd.Timestamp:
    value = pd.Timestamp(instant)
    if value.tzinfo is None:
        raise ValueError("Calendar instants must be timezone-aware")
    return value.tz_convert("UTC")


@lru_cache(maxsize=8)
def _exchange(code: str) -> Any:
    return xcals.get_calendar(code, start="1990-01-01")


@dataclass(frozen=True)
class ExchangeCalendar:
    """Exchange sessions from ``exchange_calendars`` (holidays and early closes included)."""

    code: str = "XNYS"
    name: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", f"exchange:{self.code}")

    def is_open(self, instant: pd.Timestamp) -> bool:
        return bool(_exchange(self.code).is_open_on_minute(_utc(instant)))

    def daily_close(self, session: date) -> pd.Timestamp:
        calendar = _exchange(self.code)
        label = pd.Timestamp(session)
        if not calendar.first_session <= label <= calendar.last_session:
            raise ValueError(f"{session} is outside the {self.code} calendar range")
        if not calendar.is_session(label):
            raise ValueError(f"{session} is not a {self.code} session")
        return _utc(calendar.session_close(label))


@dataclass(frozen=True)
class ContinuousCalendar:
    """Always-open market such as crypto spot (24/7)."""

    day_boundary: DayBoundary = DayBoundary.UTC_MIDNIGHT
    name: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", f"24/7:{self.day_boundary.value}")

    def is_open(self, instant: pd.Timestamp) -> bool:
        _utc(instant)
        return True

    def daily_close(self, session: date) -> pd.Timestamp:
        return self.day_boundary.interval(session)[1]


HolidayMode = Literal["closed", "thin"]
DEFAULT_OTC_HOLIDAYS = ("12-25", "01-01")


@dataclass(frozen=True)
class WeeklyOtcCalendar:
    """OTC week from Sunday open to Friday 17:00 New York, with an optional daily break.

    Configurable ASSUMPTIONS about typical broker sessions, pending empirical validation
    against Dukascopy gap patterns and final adjustment to the chosen broker:

    - FX (24/5) opens Sunday 17:00 and closes Friday 17:00 New York.
    - Spot gold opens Sunday 18:00 and pauses daily for about one hour after 17:00 New York.
    - Holidays (default Christmas and New Year's Day, as ``MM-DD``) cover the trading day that
      ends at 17:00 New York on that date, i.e. from 17:00 the previous evening.
      ``holiday_mode="closed"`` treats that window as no trading. ``"thin"`` keeps it open
      but flags it through ``is_thin`` so cost models can widen spreads.
    """

    kind: str = "fx"
    day_boundary: DayBoundary = DayBoundary.NEW_YORK_1700
    sunday_open_hour: int = 17
    daily_break_hours: int = 0
    holidays: tuple[str, ...] = DEFAULT_OTC_HOLIDAYS
    holiday_mode: HolidayMode = "closed"
    name: str = field(init=False)

    def __post_init__(self) -> None:
        if not 0 <= self.daily_break_hours < 24 or not 17 <= self.sunday_open_hour <= 23:
            raise ValueError("Invalid OTC session definition")
        if self.holiday_mode not in ("closed", "thin"):
            raise ValueError("holiday_mode must be 'closed' or 'thin'")
        for holiday in self.holidays:
            try:
                datetime.strptime(f"2024-{holiday}", "%Y-%m-%d")
            except ValueError as exc:
                raise ValueError(f"Holiday must be MM-DD: {holiday!r}") from exc
        object.__setattr__(
            self,
            "name",
            f"{self.kind}:{self.day_boundary.value}:holidays-{self.holiday_mode}"
            f"[{','.join(self.holidays)}]",
        )

    def _weekly_open(self, local: pd.Timestamp) -> bool:
        weekday, hour = local.weekday(), local.hour  # Monday=0 ... Sunday=6
        if weekday == 5 or (weekday == 4 and hour >= 17):
            return False
        if weekday == 6:
            return hour >= self.sunday_open_hour
        return not 17 <= hour < 17 + self.daily_break_hours

    def _in_holiday(self, local: pd.Timestamp) -> bool:
        # The holiday's trading day ends at 17:00 on the holiday date.
        trading_date = (local + timedelta(hours=7)).date()  # 17:00 local rolls to the next day
        return trading_date.strftime("%m-%d") in self.holidays

    def is_open(self, instant: pd.Timestamp) -> bool:
        local = _utc(instant).tz_convert(NEW_YORK)
        if not self._weekly_open(local):
            return False
        return not (self.holiday_mode == "closed" and self._in_holiday(local))

    def is_thin(self, instant: pd.Timestamp) -> bool:
        """True inside a holiday window when holidays are modeled as thin sessions."""
        local = _utc(instant).tz_convert(NEW_YORK)
        return self.holiday_mode == "thin" and self._weekly_open(local) and self._in_holiday(local)

    def daily_close(self, session: date) -> pd.Timestamp:
        start, end = self.day_boundary.interval(session)
        # Hour sampling is exact because every schedule edge falls on a whole New York hour.
        hours = int((end - start).total_seconds()) // 3600
        if not any(self.is_open(start + timedelta(hours=k)) for k in range(hours)):
            raise ValueError(f"{session} contains no {self.kind} trading time")
        return end


def forex_calendar(
    day_boundary: DayBoundary = DayBoundary.NEW_YORK_1700,
    *,
    holidays: tuple[str, ...] = DEFAULT_OTC_HOLIDAYS,
    holiday_mode: HolidayMode = "closed",
) -> WeeklyOtcCalendar:
    return WeeklyOtcCalendar("fx", day_boundary, holidays=holidays, holiday_mode=holiday_mode)


def metals_calendar(
    day_boundary: DayBoundary = DayBoundary.NEW_YORK_1700,
    *,
    holidays: tuple[str, ...] = DEFAULT_OTC_HOLIDAYS,
    holiday_mode: HolidayMode = "closed",
) -> WeeklyOtcCalendar:
    return WeeklyOtcCalendar(
        "metals",
        day_boundary,
        sunday_open_hour=18,
        daily_break_hours=1,
        holidays=holidays,
        holiday_mode=holiday_mode,
    )


CALENDAR_CHOICES = ("xnys", "crypto", "fx", "metals")


def calendar_by_name(name: str) -> MarketCalendar:
    """Default calendar per asset class; each keeps its documented default day boundary."""
    factories: dict[str, Callable[[], MarketCalendar]] = {
        "xnys": lambda: ExchangeCalendar("XNYS"),
        "crypto": ContinuousCalendar,
        "fx": forex_calendar,
        "metals": metals_calendar,
    }
    if name not in factories:
        raise ValueError(f"Unknown calendar {name!r}; choose one of {CALENDAR_CHOICES}")
    return factories[name]()


def bar_close_time(
    label: pd.Timestamp, timeframe: Timeframe, calendar: MarketCalendar
) -> pd.Timestamp:
    """Close instant of a bar. Daily labels are UTC-midnight dates; intraday labels are opens."""
    value = _utc(label)
    if timeframe is Timeframe.D1:
        if value != value.normalize():
            raise ValueError("Daily bar labels must be UTC midnight dates")
        return calendar.daily_close(value.date())
    if not calendar.is_open(value):
        raise ValueError(f"Bar opens while {calendar.name} is closed: {value}")
    return value + timeframe.duration


def drop_unclosed_bars(
    dataset: NormalizedMarketData,
    *,
    timeframe: Timeframe,
    calendar: MarketCalendar,
    now: datetime,
) -> NormalizedMarketData:
    """Remove bars whose close has not passed at ``now``; they are never valid features."""
    current = _utc(now)
    timestamps = dataset.frame["timestamp"]
    closes = [bar_close_time(ts, timeframe, calendar) for ts in timestamps]
    keep = [close <= current for close in closes]
    if not any(keep):
        raise ValueError("No closed bars remain after the closed-candle guard")
    if keep != sorted(keep, reverse=True):
        raise ValueError("Unclosed bars must form a trailing suffix of the series")
    if all(keep):
        return dataset
    kept = dataset.frame.loc[keep].reset_index(drop=True)
    dropped = tuple(pd.Timestamp(ts) for ts, ok in zip(timestamps, keep, strict=True) if not ok)
    last = kept["timestamp"].iloc[-1]
    report = replace(
        dataset.report,
        output_rows=len(kept),
        missing_weekdays=tuple(d for d in dataset.report.missing_weekdays if d <= last),
    )
    return NormalizedMarketData(frame=kept, report=report, dropped_unclosed=dropped)

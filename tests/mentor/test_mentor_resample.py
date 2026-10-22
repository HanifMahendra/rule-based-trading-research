from __future__ import annotations

from collections.abc import Callable
from datetime import time

import numpy as np
import pandas as pd
import pytest

from trading_agent.market_data.calendars import (
    ContinuousCalendar,
    Timeframe,
    forex_calendar,
    metals_calendar,
)
from trading_agent.mentor.data import (
    Bars5m,
    DataLoadError,
    SessionGrid,
    compare_with_reference,
    open_mask,
    resample,
    validate_5m_frame,
)

BarFactory = Callable[[str, str], pd.DataFrame]


def _load(bars: pd.DataFrame) -> Bars5m:
    raw = bars.copy()
    raw["timestamp"] = raw["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return validate_5m_frame(raw, source_timezone="UTC", calendar=metals_calendar())


def _row(htf: pd.DataFrame, open_time: str) -> pd.Series:
    match = htf[htf["open_time"] == pd.Timestamp(open_time, tz="UTC")]
    assert len(match) == 1, open_time
    return match.iloc[0]


@pytest.mark.parametrize(
    "window",
    [("2024-03-07", "2024-03-14"), ("2024-10-31", "2024-11-06"), ("2024-12-22", "2025-01-04")],
)
def test_open_mask_matches_the_calendar_minute_by_minute(window: tuple[str, str]) -> None:
    # Windows cover both US DST changes, weekends, the daily break and the holiday closures.
    calendar = metals_calendar()
    slots = pd.date_range(*window, freq="5min", tz="UTC", inclusive="left")
    expected = np.array([calendar.is_open(slot) for slot in slots])
    np.testing.assert_array_equal(open_mask(calendar, slots), expected)


def test_open_mask_supports_other_calendars() -> None:
    slots = pd.date_range("2024-01-06", periods=10, freq="5min", tz="UTC")
    assert open_mask(ContinuousCalendar(), slots).all()
    assert not open_mask(forex_calendar(), slots).any()  # Saturday
    with pytest.raises(ValueError, match="timezone-aware"):
        open_mask(metals_calendar(), pd.date_range("2024-01-06", periods=2, freq="5min"))


def test_winter_4h_grid_is_anchored_at_17_new_york(bars: BarFactory) -> None:
    htf = resample(_load(bars("2024-01-08 00:00", "2024-01-10 00:00")), Timeframe.H4).frame
    # New York winter is UTC-5: 17:00, 21:00, 01:00, ... New York = 22, 02, 06, 10, 14, 18 UTC.
    hours = sorted(set(htf["open_time"].dt.hour))
    assert hours == [2, 6, 10, 14, 18, 22]
    assert (htf["close_time"] - htf["open_time"] == pd.Timedelta(4, unit="h")).all()


def test_summer_4h_grid_moves_with_daylight_saving_time(bars: BarFactory) -> None:
    htf = resample(_load(bars("2024-07-08 00:00", "2024-07-10 00:00")), Timeframe.H4).frame
    assert sorted(set(htf["open_time"].dt.hour)) == [1, 5, 9, 13, 17, 21]


def test_grid_shifts_across_the_spring_dst_change(bars: BarFactory) -> None:
    htf = resample(_load(bars("2024-03-08 12:00", "2024-03-11 16:00")), Timeframe.H4).frame
    friday = htf[htf["open_time"] < pd.Timestamp("2024-03-09", tz="UTC")]
    monday = htf[htf["open_time"] >= pd.Timestamp("2024-03-11", tz="UTC")]
    assert set(friday["open_time"].dt.hour) == {10, 14, 18}  # EST: 05, 09, 13 New York
    assert set(monday["open_time"].dt.hour) == {1, 5, 9, 13}  # EDT: 21:00 ... 09:00 New York
    # The Sunday open candle is the 17:00 New York bucket (21:00 UTC in EDT), opened at 18:00.
    sunday = _row(htf, "2024-03-10 21:00")
    assert sunday["bar_count"] == sunday["expected_bar_count"] == 36
    assert sunday["complete"]


def test_ohlcv_aggregation(bars: BarFactory) -> None:
    source = bars("2024-01-08 10:00", "2024-01-08 14:00")
    htf = resample(_load(source), Timeframe.H4).frame
    row = _row(htf, "2024-01-08 10:00")
    assert row["open"] == source["open"].iloc[0]
    assert row["high"] == source["high"].max()
    assert row["low"] == source["low"].min()
    assert row["close"] == source["close"].iloc[-1]
    assert row["volume"] == source["volume"].sum()
    assert row["bar_count"] == row["expected_bar_count"] == 48
    assert row["complete"]
    assert row["close_time"] == pd.Timestamp("2024-01-08 14:00", tz="UTC")


def test_daily_break_does_not_make_a_candle_incomplete(bars: BarFactory) -> None:
    htf = resample(_load(bars("2024-01-08 18:00", "2024-01-09 06:00")), Timeframe.H4).frame
    evening = _row(htf, "2024-01-08 22:00")  # 17:00-21:00 New York, break 17:00-18:00
    assert evening["bar_count"] == evening["expected_bar_count"] == 36
    assert evening["complete"]


def test_missing_bar_makes_a_candle_incomplete(bars: BarFactory) -> None:
    source = bars("2024-01-08 10:00", "2024-01-08 18:00")
    source = source[source["timestamp"] != pd.Timestamp("2024-01-08 15:00", tz="UTC")]
    htf = resample(_load(source), Timeframe.H4).frame
    assert _row(htf, "2024-01-08 10:00")["complete"]
    damaged = _row(htf, "2024-01-08 14:00")
    assert (damaged["bar_count"], damaged["expected_bar_count"]) == (47, 48)
    assert not damaged["complete"]


def test_partial_first_and_last_candles_are_incomplete(bars: BarFactory) -> None:
    htf = resample(_load(bars("2024-01-08 11:00", "2024-01-08 17:00")), Timeframe.H4).frame
    assert list(htf["complete"]) == [False, False]


def test_bucket_without_bars_is_reported_missing_not_fabricated(bars: BarFactory) -> None:
    source = bars("2024-01-08 10:00", "2024-01-08 22:00")
    hole = (source["timestamp"] >= pd.Timestamp("2024-01-08 14:00", tz="UTC")) & (
        source["timestamp"] < pd.Timestamp("2024-01-08 18:00", tz="UTC")
    )
    result = resample(_load(source[~hole]), Timeframe.H4)
    assert list(result.frame["open_time"].dt.hour) == [10, 18]
    assert result.missing_buckets == (pd.Timestamp("2024-01-08 14:00", tz="UTC"),)


def test_weekend_buckets_are_not_missing(bars: BarFactory) -> None:
    result = resample(_load(bars("2024-01-12 14:00", "2024-01-15 02:00")), Timeframe.H4)
    assert result.missing_buckets == ()
    assert result.frame["complete"].all()


def test_1h_grid_and_completeness(bars: BarFactory) -> None:
    result = resample(_load(bars("2024-01-08 20:00", "2024-01-09 01:00")), Timeframe.H1)
    frame = result.frame
    # 22:00 UTC is the daily break: no bars and none expected, so it is neither a row nor missing.
    assert list(frame["open_time"].dt.hour) == [20, 21, 23, 0]
    assert frame["complete"].all()
    assert result.missing_buckets == ()


def test_custom_grid_parameter(bars: BarFactory) -> None:
    grid = SessionGrid(anchor=time(0, 0), timezone="UTC")
    htf = resample(_load(bars("2024-01-08 00:00", "2024-01-09 00:00")), Timeframe.H4, grid=grid)
    assert sorted(set(htf.frame["open_time"].dt.hour)) == [0, 4, 8, 12, 16, 20]
    assert htf.grid == grid


def test_invalid_grids_and_timeframes_fail(bars: BarFactory) -> None:
    with pytest.raises(ValueError, match="5-minute"):
        SessionGrid(anchor=time(17, 3))
    with pytest.raises(ValueError, match="timezone"):
        SessionGrid(timezone="Mars/Olympus")
    loaded = _load(bars("2024-01-08 00:00", "2024-01-08 01:00"))
    with pytest.raises(ValueError, match="1h or 4h"):
        resample(loaded, Timeframe.D1)


def test_prefix_resample_never_changes_closed_candles(bars: BarFactory) -> None:
    """Future mutation: candles that closed before the cut are identical with or without the
    data after it; only the candle in progress at the cut differs and is flagged incomplete."""
    source = bars("2024-01-08 00:00", "2024-01-10 00:00")
    cut = pd.Timestamp("2024-01-09 12:35", tz="UTC")
    full = resample(_load(source), Timeframe.H4).frame
    mutated = source.copy()
    after = mutated["timestamp"] >= cut
    mutated.loc[after, ["open", "high", "low", "close"]] += 50.0
    prefix = resample(_load(source[~after]), Timeframe.H4).frame
    changed = resample(_load(mutated), Timeframe.H4).frame

    closed = full["close_time"] <= cut
    pd.testing.assert_frame_equal(
        full[closed].reset_index(drop=True), prefix[prefix["close_time"] <= cut]
    )
    pd.testing.assert_frame_equal(
        full[closed].reset_index(drop=True),
        changed[changed["close_time"] <= cut].reset_index(drop=True),
    )
    assert not prefix.iloc[-1]["complete"]


def test_reference_comparison_reports_differences(bars: BarFactory) -> None:
    htf = resample(_load(bars("2024-01-08 10:00", "2024-01-08 22:00")), Timeframe.H4)
    first = _row(htf.frame, "2024-01-08 10:00")
    second = _row(htf.frame, "2024-01-08 14:00")
    reference = pd.DataFrame(
        {
            # TradingView times as shown in a WIB chart: 10:00 UTC = 17:00 WIB.
            "Timestamp": ["2024-01-08 17:00", "2024-01-08 21:00", "2024-01-09 09:00"],
            "Open": [first["open"], second["open"] + 0.5, 1.0],
            "High": [first["high"] + 0.05, second["high"], 1.0],
            "Low": [first["low"], second["low"], 1.0],
            "Close": [first["close"], second["close"], 1.0],
        }
    )

    result = compare_with_reference(
        htf, reference, reference_timezone="Asia/Jakarta", tolerance=0.1
    )

    assert [row.open_time for row in result.rows] == [
        pd.Timestamp("2024-01-08 10:00", tz="UTC"),
        pd.Timestamp("2024-01-08 14:00", tz="UTC"),
        pd.Timestamp("2024-01-09 02:00", tz="UTC"),
    ]
    matched, shifted, absent = result.rows
    assert matched.within_tolerance
    assert matched.max_abs_diff == pytest.approx(0.05)
    assert not shifted.within_tolerance
    assert shifted.max_abs_diff == pytest.approx(0.5)
    assert not absent.found
    assert not absent.within_tolerance
    assert not result.all_within_tolerance


def test_reference_comparison_validates_inputs(bars: BarFactory) -> None:
    htf = resample(_load(bars("2024-01-08 10:00", "2024-01-08 14:00")), Timeframe.H4)
    reference = pd.DataFrame(
        {"timestamp": ["2024-01-08 10:00"], "open": [1.0], "high": [1.0], "low": [1.0]}
    )
    with pytest.raises(DataLoadError, match="close"):
        compare_with_reference(htf, reference, reference_timezone="UTC", tolerance=0.1)
    reference["close"] = 1.0
    with pytest.raises(ValueError, match="tolerance"):
        compare_with_reference(htf, reference, reference_timezone="UTC", tolerance=0.0)


@pytest.mark.parametrize(
    ("start", "end", "wib_label"),
    [
        # Owner's TradingView check (XAUUSD OANDA 4H, chart in UTC+7), 2026-10-19.
        ("2026-03-05 12:00", "2026-03-06 00:00", "2026-03-06 01:00"),  # Friday, EST
        ("2026-03-08 20:00", "2026-03-09 03:00", "2026-03-09 04:00"),  # Monday week open, EDT
        ("2025-11-02 20:00", "2025-11-03 06:00", "2025-11-03 09:00"),  # Monday, EST
    ],
)
def test_4h_grid_matches_owner_tradingview_observations(
    bars: BarFactory, start: str, end: str, wib_label: str
) -> None:
    htf = resample(_load(bars(start, end)), Timeframe.H4).frame
    labels = set(htf["open_time"].dt.tz_convert("Asia/Jakarta"))
    assert pd.Timestamp(wib_label, tz="Asia/Jakarta") in labels


@pytest.mark.parametrize(
    ("start", "end", "week_open_utc"),
    [
        ("2026-03-08 12:00", "2026-03-09 03:00", "2026-03-08 21:00"),  # EDT: 17:00 NY = 04:00 WIB
        ("2025-11-02 12:00", "2025-11-03 06:00", "2025-11-02 22:00"),  # EST: 17:00 NY = 05:00 WIB
    ],
)
def test_week_opening_candle_is_complete_although_its_first_hour_is_closed(
    bars: BarFactory, start: str, end: str, week_open_utc: str
) -> None:
    # The candle is labeled at the 17:00 New York grid point; metals open at 18:00, so the
    # first hour is an expected closure and must not make the candle incomplete.
    candle = _row(resample(_load(bars(start, end)), Timeframe.H4).frame, week_open_utc)
    assert candle["bar_count"] == candle["expected_bar_count"] == 36
    assert candle["complete"]

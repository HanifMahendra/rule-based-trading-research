from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from trading_agent.market_data.calendars import metals_calendar
from trading_agent.mentor.data import Bars5m, DataLoadError, load_5m_csv, to_wib, validate_5m_frame

BarFactory = Callable[[str, str], pd.DataFrame]
CsvWriter = Callable[[pd.DataFrame, Path], Path]

# 2024-01-08 is a Monday in New York winter time (UTC-5): the metals daily break is
# 22:00-23:00 UTC, the Friday close is 22:00 UTC and the Sunday open 23:00 UTC.
MONDAY = "2024-01-08"


def _raw(bars: pd.DataFrame) -> pd.DataFrame:
    raw = bars.copy()
    raw["timestamp"] = raw["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return raw


def _validate(raw: pd.DataFrame, **kwargs: Any) -> Bars5m:
    options: dict[str, Any] = {"source_timezone": "UTC", "calendar": metals_calendar()}
    options.update(kwargs)
    return validate_5m_frame(raw, **options)


def test_csv_round_trip_stores_utc_and_reports_no_gaps(
    tmp_path: Path, bars: BarFactory, csv_writer: CsvWriter
) -> None:
    source = bars(f"{MONDAY} 00:00", f"{MONDAY} 06:00")
    path = csv_writer(source, tmp_path / "xauusd.csv")

    loaded = load_5m_csv(path, source_timezone="UTC", calendar=metals_calendar())

    assert list(loaded.frame.columns) == ["timestamp", "open", "high", "low", "close", "volume"]
    assert str(loaded.frame["timestamp"].dt.tz) == "UTC"
    pd.testing.assert_series_equal(loaded.frame["timestamp"], source["timestamp"])
    pd.testing.assert_series_equal(loaded.frame["close"], source["close"])
    report = loaded.report
    assert report.rows_read == report.rows_loaded == len(source) == 72
    assert report.gaps == ()
    assert report.first_open == pd.Timestamp(f"{MONDAY} 00:00", tz="UTC")
    assert report.last_open == pd.Timestamp(f"{MONDAY} 05:55", tz="UTC")
    assert report.source == str(path)
    assert report.calendar == metals_calendar().name


def test_column_names_are_case_insensitive_and_extra_columns_are_reported(
    bars: BarFactory,
) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30"))
    raw = raw.rename(columns={"timestamp": " Timestamp ", "close": "CLOSE"})
    raw["spread"] = 0.3

    loaded = _validate(raw)

    assert loaded.report.ignored_columns == ("spread",)
    assert "spread" not in loaded.frame.columns


@pytest.mark.parametrize("missing", ["timestamp", "open", "high", "low", "close", "volume"])
def test_missing_required_column_fails(bars: BarFactory, missing: str) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30")).drop(columns=missing)
    with pytest.raises(DataLoadError, match=missing):
        _validate(raw)


def test_empty_input_fails(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30")).iloc[0:0]
    with pytest.raises(DataLoadError, match="no rows"):
        _validate(raw)


def test_naive_timestamps_are_interpreted_in_the_declared_source_timezone(
    bars: BarFactory,
) -> None:
    utc_bars = bars(f"{MONDAY} 00:00", f"{MONDAY} 01:00")
    raw = _raw(utc_bars)
    shifted = utc_bars["timestamp"].dt.tz_convert("Etc/GMT-2")  # UTC+2 wall clock
    raw["timestamp"] = shifted.dt.strftime("%Y-%m-%d %H:%M:%S")

    loaded = _validate(raw, source_timezone="Etc/GMT-2")

    pd.testing.assert_series_equal(loaded.frame["timestamp"], utc_bars["timestamp"])


def test_timestamps_with_offsets_are_converted_to_utc(bars: BarFactory) -> None:
    utc_bars = bars(f"{MONDAY} 00:00", f"{MONDAY} 01:00")
    raw = _raw(utc_bars)
    raw["timestamp"] = utc_bars["timestamp"].dt.tz_convert("Etc/GMT-2").map(
        lambda ts: ts.isoformat()
    )

    loaded = _validate(raw)

    pd.testing.assert_series_equal(loaded.frame["timestamp"], utc_bars["timestamp"])


def test_mixing_timestamps_with_and_without_offset_fails(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30"))
    raw.loc[1, "timestamp"] = "2024-01-08T00:05:00+00:00"
    with pytest.raises(DataLoadError, match="offset"):
        _validate(raw)


def test_nonexistent_local_time_in_source_timezone_fails(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:15"))
    raw.loc[0, "timestamp"] = "2024-03-10 02:30:00"  # skipped by the US spring-forward change
    with pytest.raises(DataLoadError, match="timezone"):
        _validate(raw, source_timezone="America/New_York")


def test_unparseable_timestamp_fails(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:15"))
    raw.loc[1, "timestamp"] = "not a time"
    with pytest.raises(DataLoadError, match="timestamp"):
        _validate(raw)


def test_explicit_timestamp_format_parses_dukascopy_style(bars: BarFactory) -> None:
    source = bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30")
    raw = _raw(source)
    raw["timestamp"] = source["timestamp"].dt.strftime("%d.%m.%Y %H:%M:%S.000")

    loaded = _validate(raw, timestamp_format="%d.%m.%Y %H:%M:%S.%f")

    pd.testing.assert_series_equal(loaded.frame["timestamp"], source["timestamp"])


def test_exact_duplicates_are_removed_and_reported(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30"))
    raw = pd.concat([raw.iloc[:3], raw.iloc[2:3], raw.iloc[3:]], ignore_index=True)

    loaded = _validate(raw)

    report = loaded.report
    assert report.rows_read == 7
    assert report.rows_loaded == 6
    assert report.exact_duplicates_removed == (pd.Timestamp(f"{MONDAY} 00:10", tz="UTC"),)


def test_conflicting_duplicates_fail(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30"))
    conflict = raw.iloc[2:3].copy()
    conflict["volume"] = conflict["volume"] + 1.0
    raw = pd.concat([raw.iloc[:3], conflict, raw.iloc[3:]], ignore_index=True)
    with pytest.raises(DataLoadError, match="Conflicting duplicate"):
        _validate(raw)


def test_unsorted_timestamps_fail(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30"))
    raw = raw.iloc[[0, 2, 1, 3, 4, 5]].reset_index(drop=True)
    with pytest.raises(DataLoadError, match="increasing"):
        _validate(raw)


def test_off_grid_timestamp_fails(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30"))
    raw.loc[3, "timestamp"] = "2024-01-08 00:16:00"
    with pytest.raises(DataLoadError, match="5-minute grid"):
        _validate(raw)


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("high", 1000.0, "high"),
        ("low", 3000.0, "low"),
        ("open", -1.0, "positive"),
        ("close", float("nan"), "missing"),
        ("close", float("inf"), "finite"),
        ("volume", -5.0, "volume"),
        ("open", "abc", "numeric"),
    ],
)
def test_invalid_prices_fail(bars: BarFactory, column: str, value: object, message: str) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30")).astype({column: object})
    raw.loc[2, column] = value
    with pytest.raises(DataLoadError, match=message):
        _validate(raw)


def test_gaps_are_reported_and_classified_against_the_calendar(bars: BarFactory) -> None:
    source = bars(f"{MONDAY} 20:00", "2024-01-09 01:00")
    missing = pd.to_datetime(["2024-01-09 00:10", "2024-01-09 00:15"]).tz_localize("UTC")
    raw = _raw(source[~source["timestamp"].isin(missing)])

    report = _validate(raw).report

    assert len(report.gaps) == 2
    daily_break, hole = report.gaps
    assert daily_break.start == pd.Timestamp(f"{MONDAY} 22:00", tz="UTC")
    assert daily_break.end == pd.Timestamp(f"{MONDAY} 23:00", tz="UTC")
    assert (daily_break.missing_bars, daily_break.missing_open_bars) == (12, 0)
    assert daily_break.expected
    assert hole.start == missing[0]
    assert (hole.missing_bars, hole.missing_open_bars) == (2, 2)
    assert not hole.expected
    assert report.unexpected_gaps == (hole,)


def test_gap_overlapping_a_closure_is_unexpected(bars: BarFactory) -> None:
    source = bars(f"{MONDAY} 20:00", "2024-01-09 01:00")
    keep = (source["timestamp"] < pd.Timestamp(f"{MONDAY} 21:50", tz="UTC")) | (
        source["timestamp"] >= pd.Timestamp(f"{MONDAY} 23:00", tz="UTC")
    )

    (gap,) = _validate(_raw(source[keep])).report.gaps

    assert (gap.missing_bars, gap.missing_open_bars, gap.expected) == (14, 2, False)


def test_weekend_gap_is_expected(bars: BarFactory) -> None:
    raw = _raw(bars("2024-01-12 20:00", "2024-01-15 00:00"))

    (gap,) = _validate(raw).report.gaps

    assert gap.start == pd.Timestamp("2024-01-12 22:00", tz="UTC")  # Friday 17:00 New York
    assert gap.end == pd.Timestamp("2024-01-14 23:00", tz="UTC")  # Sunday 18:00 New York
    assert gap.expected


def _with_weekend_fillers(raw: pd.DataFrame, price: float = 2000.0) -> pd.DataFrame:
    """Append Dukascopy-style flat zero-volume bars for Friday 22:00 to Sunday 23:00 UTC."""
    slots = pd.date_range("2024-01-12 22:00", "2024-01-14 23:00", freq="5min", inclusive="left")
    fillers = pd.DataFrame(
        {
            "timestamp": slots.strftime("%Y-%m-%d %H:%M:%S"),
            "open": price,
            "high": price,
            "low": price,
            "close": price,
            "volume": 0.0,
        }
    )
    combined = pd.concat([raw, fillers], ignore_index=True)
    return combined.sort_values("timestamp", ignore_index=True)


def test_flat_zero_volume_bars_in_closed_windows_are_dropped_and_counted(
    bars: BarFactory,
) -> None:
    raw = _with_weekend_fillers(_raw(bars("2024-01-12 20:00", "2024-01-15 01:00")))

    report = _validate(raw).report

    assert report.closed_session_flat_bars_dropped == 588  # 49 hours of 5M slots
    assert report.rows_loaded == report.rows_read - 588
    assert report.flat_zero_volume_bars == 0
    (weekend,) = report.gaps
    assert weekend.expected


def test_moving_bar_in_a_closed_window_fails_with_a_calendar_hint(bars: BarFactory) -> None:
    raw = _with_weekend_fillers(_raw(bars("2024-01-12 20:00", "2024-01-15 01:00")))
    saturday = raw["timestamp"] == "2024-01-13 10:00:00"
    raw.loc[saturday, "high"] = 2001.0

    with pytest.raises(DataLoadError, match="calendar assumptions"):
        _validate(raw)


def test_flat_bar_with_volume_in_a_closed_window_fails(bars: BarFactory) -> None:
    raw = _with_weekend_fillers(_raw(bars("2024-01-12 20:00", "2024-01-15 01:00")))
    raw.loc[raw["timestamp"] == "2024-01-13 10:00:00", "volume"] = 3.0

    with pytest.raises(DataLoadError, match="2024-01-13T10:00:00"):
        _validate(raw)


def test_only_closed_window_fillers_fail(bars: BarFactory) -> None:
    raw = _with_weekend_fillers(_raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:15")).iloc[0:0])
    with pytest.raises(DataLoadError, match="no rows"):
        _validate(raw)


def test_flat_zero_volume_bars_in_open_sessions_are_counted_not_removed(
    bars: BarFactory,
) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30"))
    raw.loc[1, ["open", "high", "low", "close", "volume"]] = [2000.0, 2000.0, 2000.0, 2000.0, 0.0]

    loaded = _validate(raw)

    assert loaded.report.flat_zero_volume_bars == 1
    assert loaded.report.closed_session_flat_bars_dropped == 0
    assert loaded.report.rows_loaded == 6


def test_unknown_source_timezone_fails(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:15"))
    with pytest.raises(DataLoadError, match="timezone"):
        _validate(raw, source_timezone="Mars/Olympus")


def test_wib_display_is_utc_plus_seven() -> None:
    converted = to_wib(pd.Series(pd.to_datetime(["2026-09-29 08:00"]).tz_localize("UTC")))
    assert converted.iloc[0] == pd.Timestamp("2026-09-29 15:00", tz="Asia/Jakarta")
    with pytest.raises(ValueError, match="timezone-aware"):
        to_wib(pd.Series(pd.to_datetime(["2026-09-29 08:00"])))


def test_duplicate_column_names_fail(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:15"))
    raw["CLOSE"] = raw["close"]
    with pytest.raises(DataLoadError, match="Duplicate column"):
        _validate(raw)


def test_datetime_columns_are_accepted_directly(bars: BarFactory) -> None:
    source = bars(f"{MONDAY} 00:00", f"{MONDAY} 00:30")
    aware = _validate(source)
    pd.testing.assert_series_equal(aware.frame["timestamp"], source["timestamp"])
    naive = source.assign(timestamp=source["timestamp"].dt.tz_localize(None))
    pd.testing.assert_series_equal(_validate(naive).frame["timestamp"], source["timestamp"])


def test_empty_timestamp_fails(bars: BarFactory) -> None:
    raw = _raw(bars(f"{MONDAY} 00:00", f"{MONDAY} 00:15"))
    raw.loc[1, "timestamp"] = " "
    with pytest.raises(DataLoadError, match="Empty timestamp"):
        _validate(raw)

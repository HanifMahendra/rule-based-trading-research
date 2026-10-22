from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trading_agent.market_data.calendars import metals_calendar
from trading_agent.mentor.data import DataLoadError, load_5m_csv
from trading_agent.mentor.data.histdata import (
    aggregate_to_5m,
    convert_histdata,
    histdata_clock_to_utc,
    read_histdata_m1,
    read_slot_bounds,
    validate_histdata_m1,
)
from trading_agent.mentor.detectors import candles_from_bars


def _to_histdata_clock(utc: pd.DatetimeIndex) -> pd.Series:
    """Inverse of the documented clock: London wall time minus five hours, as raw text."""
    london = utc.tz_convert("Europe/London").tz_localize(None) - pd.Timedelta(5, unit="h")
    return pd.Series(london.strftime("%Y%m%d %H%M%S"))


def _m1_lines(start: str, end: str, drop: tuple[str, ...] = ()) -> list[str]:
    calendar = metals_calendar()
    slots = pd.date_range(start, end, freq="1min", tz="UTC", inclusive="left")
    slots = slots[[calendar.is_open(s) for s in slots]]
    slots = slots[~slots.isin(pd.DatetimeIndex(pd.to_datetime(list(drop), utc=True)))]
    base = 2000.0 + np.arange(len(slots)) * 0.01
    raw = _to_histdata_clock(slots)
    return [
        f"{ts};{b:.6f};{b + 0.02:.6f};{b - 0.02:.6f};{b + 0.005:.6f};0"
        for ts, b in zip(raw, base, strict=True)
    ]


def _zip(path: Path, lines: list[str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("DAT_ASCII_XAUUSD_M1_TEST.csv", "\n".join(lines) + "\n")
        archive.writestr("DAT_ASCII_XAUUSD_M1_TEST.txt", "status report")
    return path


@pytest.mark.parametrize(
    ("raw", "utc"),
    [
        ("20240102 120000", "2024-01-02 17:00"),  # winter: London GMT, raw = UTC-5
        ("20240705 083000", "2024-07-05 12:30"),  # summer: London BST, raw = UTC-4 (NFP 08:30 ET)
        ("20240315 155900", "2024-03-15 20:59"),  # US DST, EU not yet: last bar 16:59 New York
        ("20241101 073000", "2024-11-01 12:30"),  # EU DST ended, US not yet: NFP 08:30 EDT
    ],
)
def test_histdata_clock_is_london_minus_five_hours(raw: str, utc: str) -> None:
    parsed = histdata_clock_to_utc(pd.Series(pd.to_datetime([raw], format="%Y%m%d %H%M%S")))
    assert parsed.iloc[0] == pd.Timestamp(utc, tz="UTC")


def test_read_zip_and_plain_csv(tmp_path: Path) -> None:
    lines = _m1_lines("2024-01-08 10:00", "2024-01-08 10:10")
    zipped = _zip(tmp_path / "a.zip", lines)
    plain = tmp_path / "b.csv"
    plain.write_text("\n".join(lines) + "\n", encoding="utf-8")

    from_zip = read_histdata_m1([zipped])
    from_csv = read_histdata_m1([plain])

    pd.testing.assert_frame_equal(from_zip, from_csv)
    assert list(from_zip.columns) == ["timestamp", "open", "high", "low", "close", "volume"]
    assert from_zip["timestamp"].iloc[0] == pd.Timestamp("2024-01-08 10:00", tz="UTC")


def test_zip_without_exactly_one_csv_fails(tmp_path: Path) -> None:
    path = tmp_path / "bad.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("readme.txt", "x")
    with pytest.raises(DataLoadError, match="exactly one CSV"):
        read_histdata_m1([path])


def test_malformed_line_fails(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    path.write_text("20240108 100000;1;2;0.5\n", encoding="utf-8")
    with pytest.raises(DataLoadError, match="6 fields"):
        read_histdata_m1([path])


def test_aggregation_labels_open_time_and_never_fills(tmp_path: Path) -> None:
    lines = _m1_lines(
        "2024-01-08 10:00",
        "2024-01-08 10:20",
        drop=("2024-01-08 10:07", "2024-01-08 10:10", "2024-01-08 10:11", "2024-01-08 10:12",
              "2024-01-08 10:13", "2024-01-08 10:14"),
    )
    source = read_histdata_m1([_zip(tmp_path / "a.zip", lines)])
    m1 = validate_histdata_m1(source, metals_calendar())

    five, partial = aggregate_to_5m(m1)

    assert list(five["timestamp"].dt.strftime("%H:%M")) == ["10:00", "10:05", "10:15"]
    assert list(five["m1_bars"]) == [5, 4, 5]
    assert partial == 1
    first_minutes = m1.frame.iloc[:5]
    row = five.iloc[0]
    assert row["open"] == first_minutes["open"].iloc[0]
    assert row["high"] == first_minutes["high"].max()
    assert row["low"] == first_minutes["low"].min()
    assert row["close"] == first_minutes["close"].iloc[-1]


def test_m1_bar_moving_in_a_closed_window_fails(tmp_path: Path) -> None:
    lines = _m1_lines("2024-01-12 21:50", "2024-01-12 22:00")  # Friday close 22:00 UTC
    lines.append("20240113 050000;2000.0;2001.0;1999.0;2000.5;0")  # Saturday
    with pytest.raises(DataLoadError, match="closed"):
        validate_histdata_m1(read_histdata_m1([_zip(tmp_path / "a.zip", lines)]), metals_calendar())


def test_convert_writes_a_loadable_5m_csv_and_refuses_overwrite(tmp_path: Path) -> None:
    sources = [
        _zip(tmp_path / "w1.zip", _m1_lines("2024-03-14 12:00", "2024-03-16 00:00")),
        _zip(tmp_path / "w2.zip", _m1_lines("2024-03-17 21:00", "2024-03-18 03:00")),
    ]
    output = tmp_path / "xauusd_5m.csv"

    result = convert_histdata(sources, output, metals_calendar())

    loaded = load_5m_csv(output, source_timezone="UTC", calendar=metals_calendar())
    assert loaded.report.rows_loaded == result.bars_5m
    assert loaded.report.unexpected_gaps == ()
    assert loaded.report.ignored_columns == ("m1_bars",)
    manifest = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert manifest["clock"] == "Europe/London wall time minus 5 hours"
    assert [s["file"] for s in manifest["sources"]] == ["w1.zip", "w2.zip"]
    assert len(manifest["sources"][0]["sha256"]) == 64
    with pytest.raises(FileExistsError):
        convert_histdata(sources, output, metals_calendar())


def test_conflicting_resent_minutes_are_dropped_with_their_5m_slot(tmp_path: Path) -> None:
    lines = _m1_lines("2024-01-08 10:00", "2024-01-08 10:20")
    # The source re-sends 10:07 later with different values (a conflict), repeats 10:12 exactly
    # (harmless; removed by the loader) and swaps 10:15 and 10:16 (distinct rows out of order).
    fields = lines[7].split(";")
    resent_0707 = ";".join([fields[0], "1999.000000", fields[2], "1998.500000", *fields[4:]])
    rows = [*lines[:9], resent_0707, *lines[9:13], lines[12], *lines[13:15]]
    rows += [lines[16], lines[15], *lines[17:]]
    output = tmp_path / "out.csv"

    result = convert_histdata([_zip(tmp_path / "a.zip", rows)], output, metals_calendar())

    assert result.conflicting_minutes == (pd.Timestamp("2024-01-08 10:07", tz="UTC"),)
    assert result.excluded_5m_slots == (pd.Timestamp("2024-01-08 10:05", tz="UTC"),)
    assert result.reordered_rows == 1
    loaded = load_5m_csv(output, source_timezone="UTC", calendar=metals_calendar())
    assert list(loaded.frame["timestamp"].dt.strftime("%H:%M")) == ["10:00", "10:10", "10:15"]
    (gap,) = loaded.report.unexpected_gaps
    assert gap.start == pd.Timestamp("2024-01-08 10:05", tz="UTC")
    manifest = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert manifest["m1_conflicting_minutes_dropped"] == 1
    assert manifest["excluded_5m_slots"] == ["2024-01-08T10:05:00+00:00"]
    bounds = read_slot_bounds(output.with_suffix(".uncertain.csv"))
    assert list(bounds["slot"]) == [pd.Timestamp("2024-01-08 10:05", tz="UTC")]
    # The lowest version of 10:07 reached 1998.5; the highest high is minute 10:09's.
    assert bounds["possible_low"].iloc[0] == 1998.5
    assert bounds["possible_high"].iloc[0] == pytest.approx(2000.0 + 9 * 0.01 + 0.02)
    candles = candles_from_bars(loaded, bounds)
    after_hole = loaded.frame["timestamp"] == pd.Timestamp("2024-01-08 10:10", tz="UTC")
    row = int(np.flatnonzero(after_hole)[0])
    assert candles.hole_low[row] == 1998.5
    assert np.isnan(candles.hole_low[row - 1])

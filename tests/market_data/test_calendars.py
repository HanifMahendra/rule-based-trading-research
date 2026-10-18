from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from trading_agent.market_data.cache import create_snapshot, read_cache, read_manifest
from trading_agent.market_data.calendars import (
    ContinuousCalendar,
    DayBoundary,
    ExchangeCalendar,
    Timeframe,
    bar_close_time,
    drop_unclosed_bars,
    forex_calendar,
    metals_calendar,
)
from trading_agent.market_data.models import AdjustmentStatus, NormalizedMarketData
from trading_agent.market_data.service import ingest_from_provider
from trading_agent.market_data.validation import normalize_and_validate

NY = "America/New_York"


def ny(*args: int) -> pd.Timestamp:
    return pd.Timestamp(*args, tz=NY)


def test_exchange_daily_close_includes_dst_and_early_closes() -> None:
    xnys = ExchangeCalendar("XNYS")
    assert xnys.daily_close(date(2026, 9, 4)) == pd.Timestamp("2026-09-04 20:00", tz="UTC")
    assert xnys.daily_close(date(2026, 1, 5)) == pd.Timestamp("2026-01-05 21:00", tz="UTC")
    # Day after US Thanksgiving closes at 13:00 New York.
    assert xnys.daily_close(date(2025, 11, 28)) == ny(2025, 11, 28, 13).tz_convert("UTC")
    for closed in (date(2026, 9, 7), date(2026, 9, 5)):  # Labor Day, Saturday
        with pytest.raises(ValueError, match="not a XNYS session"):
            xnys.daily_close(closed)
    with pytest.raises(ValueError, match="outside"):
        xnys.daily_close(date(1980, 1, 2))
    assert xnys.is_open(ny(2026, 9, 4, 10))
    assert not xnys.is_open(ny(2026, 9, 4, 16, 30))


def test_continuous_calendar_day_boundaries() -> None:
    utc = ContinuousCalendar()
    assert utc.is_open(pd.Timestamp("2026-09-05 03:00", tz="UTC"))  # Saturday
    assert utc.daily_close(date(2026, 9, 5)) == pd.Timestamp("2026-09-06", tz="UTC")
    new_york = ContinuousCalendar(DayBoundary.NEW_YORK_MIDNIGHT)
    assert new_york.daily_close(date(2026, 1, 5)) == pd.Timestamp("2026-01-06 05:00", tz="UTC")
    assert new_york.daily_close(date(2026, 7, 6)) == pd.Timestamp("2026-07-07 04:00", tz="UTC")
    assert new_york.name != utc.name


def test_forex_week_opens_sunday_and_closes_friday_new_york() -> None:
    fx = forex_calendar()
    assert not fx.is_open(ny(2026, 9, 6, 16, 59))  # Sunday
    assert fx.is_open(ny(2026, 9, 6, 17))
    assert fx.is_open(ny(2026, 9, 9, 17, 30))  # no daily break for FX
    assert fx.is_open(ny(2026, 9, 11, 16, 59))  # Friday
    assert not fx.is_open(ny(2026, 9, 11, 17))
    assert not fx.is_open(ny(2026, 9, 12, 12))  # Saturday
    # The FX day labeled D ends at D 17:00 New York; DST shifts the UTC instant.
    assert fx.daily_close(date(2026, 1, 5)) == pd.Timestamp("2026-01-05 22:00", tz="UTC")
    assert fx.daily_close(date(2026, 7, 6)) == pd.Timestamp("2026-07-06 21:00", tz="UTC")
    for weekend in (date(2026, 9, 12), date(2026, 9, 13)):
        with pytest.raises(ValueError, match="no fx trading time"):
            fx.daily_close(weekend)
    # With a midnight boundary the short Sunday evening becomes its own day.
    assert forex_calendar(DayBoundary.NEW_YORK_MIDNIGHT).daily_close(date(2026, 9, 13))


def test_metals_daily_break_and_late_sunday_open() -> None:
    gold = metals_calendar()
    assert not gold.is_open(ny(2026, 9, 6, 17, 30))  # Sunday opens 18:00
    assert gold.is_open(ny(2026, 9, 6, 18))
    assert not gold.is_open(ny(2026, 9, 9, 17, 15))  # daily break
    assert gold.is_open(ny(2026, 9, 9, 18))
    assert gold.daily_close(date(2026, 9, 9)) == ny(2026, 9, 9, 17).tz_convert("UTC")


def test_intraday_close_is_open_plus_duration_and_rejects_closed_market() -> None:
    fx = forex_calendar()
    label = ny(2026, 9, 11, 16).tz_convert("UTC")
    assert bar_close_time(label, Timeframe.H1, fx) == label + timedelta(hours=1)
    assert bar_close_time(label, Timeframe.H4, ContinuousCalendar()) == label + timedelta(hours=4)
    with pytest.raises(ValueError, match="closed"):
        bar_close_time(ny(2026, 9, 12, 9).tz_convert("UTC"), Timeframe.H1, fx)
    with pytest.raises(ValueError, match="UTC midnight"):
        bar_close_time(pd.Timestamp("2026-09-04 13:30", tz="UTC"), Timeframe.D1, fx)
    with pytest.raises(ValueError, match="timezone-aware"):
        bar_close_time(pd.Timestamp("2026-09-04"), Timeframe.D1, fx)


def _daily(dates: list[str]) -> pd.DataFrame:
    count = len(dates)
    return pd.DataFrame(
        {
            "timestamp": pd.to_datetime(dates, utc=True),
            "open": [10.0] * count,
            "high": [11.0] * count,
            "low": [9.0] * count,
            "close": [10.5] * count,
            "volume": [100] * count,
        }
    )


def _normalized(dates: list[str]) -> NormalizedMarketData:
    return normalize_and_validate(
        _daily(dates), symbol="SPY", source="fixture", adjustment_status=AdjustmentStatus.ADJUSTED
    )


@pytest.mark.parametrize(
    ("now", "expected_rows"),
    [
        (ny(2026, 9, 4, 15, 59), 2),  # Friday session still trading
        (ny(2026, 9, 4, 16), 3),  # exactly at the close
        (ny(2026, 9, 5, 9), 3),
    ],
)
def test_guard_drops_only_the_in_progress_session(now: pd.Timestamp, expected_rows: int) -> None:
    dataset = _normalized(["2026-09-02", "2026-09-03", "2026-09-04"])
    guarded = drop_unclosed_bars(
        dataset,
        timeframe=Timeframe.D1,
        calendar=ExchangeCalendar(),
        now=now.to_pydatetime(),
    )
    assert len(guarded.frame) == guarded.report.output_rows == expected_rows
    assert len(guarded.dropped_unclosed) == 3 - expected_rows


def test_guard_rejects_naive_now_and_all_unclosed() -> None:
    dataset = _normalized(["2026-09-04"])
    with pytest.raises(ValueError, match="timezone-aware"):
        drop_unclosed_bars(
            dataset,
            timeframe=Timeframe.D1,
            calendar=ExchangeCalendar(),
            now=datetime(2026, 9, 5),
        )
    with pytest.raises(ValueError, match="No closed bars"):
        drop_unclosed_bars(
            dataset,
            timeframe=Timeframe.D1,
            calendar=ExchangeCalendar(),
            now=datetime(2026, 9, 4, 12, tzinfo=UTC),
        )


class PartialSessionProvider:
    """Yahoo-like provider whose final daily bar is the still-trading session."""

    name = "fixture"
    adjustment_status = AdjustmentStatus.ADJUSTED

    def fetch_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        frame = _daily(["2026-09-03 13:30", "2026-09-04 13:30"])
        frame.attrs["corporate_actions"] = {}
        return frame


def test_ingestion_never_caches_an_unclosed_session(tmp_path: Path) -> None:
    now = ny(2026, 9, 4, 11).to_pydatetime()
    snapshot = create_snapshot(tmp_path, "fixture", now)
    result = ingest_from_provider(
        PartialSessionProvider(),
        "SPY",
        date(2026, 9, 1),
        date(2026, 9, 4),
        snapshot,
        calendar=ExchangeCalendar(),
        now=now,
    )
    assert result.frame["timestamp"].tolist() == [pd.Timestamp("2026-09-03", tz="UTC")]
    assert result.dropped_unclosed == (pd.Timestamp("2026-09-04", tz="UTC"),)
    cached = read_cache(snapshot / "SPY.csv.gz")
    assert cached["timestamp"].tolist() == [pd.Timestamp("2026-09-03", tz="UTC")]
    guard = read_manifest(snapshot / "SPY.csv.gz")["closed_bar_guard"]
    assert guard == {"calendar": "exchange:XNYS", "dropped_unclosed": ["2026-09-04T00:00:00+00:00"]}


def test_calendar_registry_names_every_asset_class() -> None:
    from trading_agent.market_data.calendars import CALENDAR_CHOICES, calendar_by_name

    names = {calendar_by_name(choice).name for choice in CALENDAR_CHOICES}
    assert names == {
        "exchange:XNYS",
        "24/7:00:00 UTC",
        "fx:17:00 America/New_York:holidays-closed[12-25,01-01]",
        "metals:17:00 America/New_York:holidays-closed[12-25,01-01]",
    }
    with pytest.raises(ValueError, match="Unknown calendar"):
        calendar_by_name("nasdaq")


def test_cli_ingest_csv_applies_the_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from trading_agent.cli import main

    source = tmp_path / "btc.csv"
    _daily(["2026-09-03", "2026-09-04"]).assign(
        timestamp=lambda f: f.timestamp.dt.strftime("%Y-%m-%d")
    ).to_csv(source, index=False)

    class Frozen(datetime):
        @classmethod
        def now(cls, tz: object = None) -> Frozen:  # type: ignore[override]
            return cls(2026, 9, 4, 12, tzinfo=UTC)

    monkeypatch.setattr("trading_agent.cli.datetime", Frozen)
    monkeypatch.setenv("SIA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(
        "sys.argv",
        [
            "sia",
            "ingest-csv",
            "BTCUSDT",
            str(source),
            "--adjustment-status",
            "raw",
            "--calendar",
            "crypto",
        ],
    )
    main()
    snapshot = tmp_path / "data/cache/daily/local_csv/snapshots/20260904T120000000000Z"
    cached = read_cache(snapshot / "BTCUSDT.csv.gz")
    assert cached["timestamp"].tolist() == [pd.Timestamp("2026-09-03", tz="UTC")]
    request = read_manifest(snapshot / "BTCUSDT.csv.gz")["request"]
    assert request["path"] == "btc.csv" and len(request["sha256"]) == 64


@pytest.mark.parametrize("factory", [forex_calendar, metals_calendar])
def test_christmas_and_new_year_are_closed_by_default(factory: object) -> None:
    calendar = factory()  # type: ignore[operator]
    # Christmas 2025 is a Thursday: its trading day runs Wed 17:00 to Thu 17:00 New York.
    assert calendar.is_open(ny(2025, 12, 24, 12))
    assert not calendar.is_open(ny(2025, 12, 24, 19))
    assert not calendar.is_open(ny(2025, 12, 25, 16, 59))
    assert calendar.is_open(ny(2025, 12, 25, 19))
    for holiday in (date(2025, 12, 25), date(2026, 1, 1)):
        with pytest.raises(ValueError, match="trading time"):
            calendar.daily_close(holiday)
    assert calendar.daily_close(date(2025, 12, 26)) == ny(2025, 12, 26, 17).tz_convert("UTC")


def test_thin_holiday_mode_stays_open_and_flags_the_window() -> None:
    thin = forex_calendar(holiday_mode="thin")
    assert thin.is_open(ny(2025, 12, 25, 10)) and thin.is_thin(ny(2025, 12, 25, 10))
    assert not thin.is_thin(ny(2025, 12, 26, 10))
    assert not forex_calendar().is_thin(ny(2025, 12, 25, 10))  # closed mode: not a thin session
    assert thin.daily_close(date(2025, 12, 25)) == ny(2025, 12, 25, 17).tz_convert("UTC")
    custom = forex_calendar(holidays=("07-04",))
    assert not custom.is_open(ny(2026, 7, 3, 20)) and custom.is_open(ny(2025, 12, 25, 10))
    with pytest.raises(ValueError, match="MM-DD"):
        forex_calendar(holidays=("12/25",))
    with pytest.raises(ValueError, match="holiday_mode"):
        forex_calendar(holiday_mode="half")  # type: ignore[arg-type]

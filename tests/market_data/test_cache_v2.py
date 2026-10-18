from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from trading_agent.governance import DatasetUseDenied
from trading_agent.market_data.cache import (
    RetrievalRecord,
    create_snapshot,
    read_cache,
    read_manifest,
    write_cache,
    write_snapshot_entry,
)
from trading_agent.market_data.calendars import ExchangeCalendar
from trading_agent.market_data.models import AdjustmentStatus, NormalizedMarketData
from trading_agent.market_data.service import ingest_from_provider
from trading_agent.market_data.validation import normalize_and_validate

RETRIEVED = datetime(2026, 9, 5, 2, 30, tzinfo=UTC)
EVENTS = {"splits": {"1717415400": {"date": 1717415400, "numerator": 10, "denominator": 1}}}


def dataset(close: float = 10.5, symbol: str = "SPY") -> NormalizedMarketData:
    return normalize_and_validate(
        pd.DataFrame(
            {
                "date": ["2026-09-03", "2026-09-04"],
                "open": [10, 10],
                "high": [11, 11],
                "low": [9, 9],
                "close": [close, close],
                "volume": [100, 100],
            }
        ),
        symbol=symbol,
        source="fixture",
        adjustment_status=AdjustmentStatus.ADJUSTED,
    )


def record() -> RetrievalRecord:
    request = {"provider": "fixture", "symbol": "SPY", "start": "2026-09-01", "end": "2026-09-04"}
    return RetrievalRecord(RETRIEVED, request, "exchange:XNYS", provider_events=EVENTS)


def test_legacy_writer_refuses_to_overwrite(tmp_path: Path) -> None:
    data_path, manifest_path = write_cache(dataset(), tmp_path)
    before = (data_path.read_bytes(), manifest_path.read_bytes())
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        write_cache(dataset(close=10.75), tmp_path)
    assert (data_path.read_bytes(), manifest_path.read_bytes()) == before
    assert not list(data_path.parent.glob("*.tmp"))
    assert read_cache(data_path).attrs["cache_format_version"] == 1


def test_snapshot_round_trip_records_retrieval_and_raw_events(tmp_path: Path) -> None:
    snapshot = create_snapshot(tmp_path, "fixture", RETRIEVED)
    assert snapshot == tmp_path / "cache/daily/fixture/snapshots/20260905T023000000000Z"
    data_path, _ = write_snapshot_entry(dataset(), snapshot, record())
    frame = read_cache(data_path)
    assert frame.attrs["cache_format_version"] == 2
    assert frame.attrs["validation_tier"] == "RESEARCH_ONLY"
    manifest = read_manifest(data_path)
    assert manifest["format_version"] == 2
    assert manifest["retrieved_at"] == "2026-09-05T02:30:00+00:00"
    assert manifest["request"]["start"] == "2026-09-01"
    assert manifest["provider_events"] == EVENTS
    assert manifest["snapshot_id"] == snapshot.name
    assert manifest["timeframe"] == "1d"


def test_snapshots_are_new_directories_and_entries_are_never_replaced(tmp_path: Path) -> None:
    snapshot = create_snapshot(tmp_path, "fixture", RETRIEVED)
    with pytest.raises(FileExistsError):
        create_snapshot(tmp_path, "fixture", RETRIEVED)
    data_path, manifest_path = write_snapshot_entry(dataset(), snapshot, record())
    before = data_path.read_bytes()
    with pytest.raises(FileExistsError):
        write_snapshot_entry(dataset(close=10.75), snapshot, record())
    assert data_path.read_bytes() == before and manifest_path.exists()
    later = create_snapshot(tmp_path, "fixture", RETRIEVED.replace(minute=31))
    write_snapshot_entry(dataset(close=10.75), later, record())
    assert read_cache(later / "SPY.csv.gz")["close"].tolist() == [10.75, 10.75]
    assert read_cache(data_path)["close"].tolist() == [10.5, 10.5]


def test_snapshot_rejects_foreign_directory_bad_payload_and_naive_time(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="does not exist"):
        write_snapshot_entry(dataset(), tmp_path / "missing", record())
    stranger = create_snapshot(tmp_path, "other_source", RETRIEVED)
    with pytest.raises(ValueError, match="does not belong"):
        write_snapshot_entry(dataset(), stranger, record())
    snapshot = create_snapshot(tmp_path, "fixture", RETRIEVED)
    bad = RetrievalRecord(RETRIEVED, {}, "x", provider_events={"value": float("nan")})
    with pytest.raises(ValueError):
        write_snapshot_entry(dataset(), snapshot, bad)
    assert not list(snapshot.iterdir())  # nothing half-written
    with pytest.raises(ValueError, match="timezone-aware"):
        RetrievalRecord(datetime(2026, 9, 5), {}, "x")
    with pytest.raises(ValueError, match="timezone-aware"):
        create_snapshot(tmp_path, "fixture", datetime(2026, 9, 5))


@pytest.mark.parametrize("change", ["missing_tier", "certified_tier", "unknown_format"])
def test_reader_fails_closed_on_v2_metadata(tmp_path: Path, change: str) -> None:
    snapshot = create_snapshot(tmp_path, "fixture", RETRIEVED)
    data_path, manifest_path = write_snapshot_entry(dataset(), snapshot, record())
    manifest = json.loads(manifest_path.read_text())
    if change == "missing_tier":
        del manifest["validation_tier"]
    elif change == "certified_tier":
        manifest["validation_tier"] = "POINT_IN_TIME_CERTIFIED"
    else:
        manifest["format_version"] = 3
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises((DatasetUseDenied, ValueError)):
        read_cache(data_path)


class EventProvider:
    name = "fixture"
    adjustment_status = AdjustmentStatus.ADJUSTED

    def fetch_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        frame = dataset().frame.loc[:, ["timestamp", "open", "high", "low", "close", "volume"]]
        frame.attrs["corporate_actions"] = EVENTS
        return frame


def test_provider_ingestion_preserves_events_and_earlier_snapshots(tmp_path: Path) -> None:
    calendar = ExchangeCalendar()
    first = create_snapshot(tmp_path, "fixture", RETRIEVED)
    ingest_from_provider(
        EventProvider(), "SPY", date(2026, 9, 1), date(2026, 9, 4), first,
        calendar=calendar, now=RETRIEVED,
    )
    before = (first / "SPY.csv.gz").read_bytes()
    second_time = RETRIEVED.replace(day=6)
    second = create_snapshot(tmp_path, "fixture", second_time)
    ingest_from_provider(
        EventProvider(), "SPY", date(2026, 9, 1), date(2026, 9, 4), second,
        calendar=calendar, now=second_time,
    )
    assert (first / "SPY.csv.gz").read_bytes() == before
    manifest = read_manifest(second / "SPY.csv.gz")
    assert manifest["provider_events"] == EVENTS
    assert manifest["request"] == {
        "provider": "fixture", "symbol": "SPY", "start": "2026-09-01", "end": "2026-09-04",
        "interval": "1d",
    }

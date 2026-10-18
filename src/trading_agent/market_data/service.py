from __future__ import annotations

import hashlib
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pandas as pd

from trading_agent.market_data.cache import RetrievalRecord, write_snapshot_entry
from trading_agent.market_data.calendars import MarketCalendar, Timeframe, drop_unclosed_bars
from trading_agent.market_data.models import AdjustmentStatus, NormalizedMarketData
from trading_agent.market_data.providers import HistoricalDataProvider
from trading_agent.market_data.validation import normalize_and_validate


def ingest_from_provider(
    provider: HistoricalDataProvider,
    symbol: str,
    start: date,
    end: date,
    snapshot_dir: Path,
    *,
    calendar: MarketCalendar,
    now: datetime,
) -> NormalizedMarketData:
    """Fetch, validate and guard one symbol, then add it to a new v2 snapshot.

    ``now`` is the request time. It is both the closed-candle cutoff and ``retrieved_at``.
    """
    raw = provider.fetch_daily(symbol, start, end)
    events = raw.attrs.get("corporate_actions")
    normalized = normalize_and_validate(
        raw,
        symbol=symbol,
        source=provider.name,
        adjustment_status=provider.adjustment_status,
    )
    guarded = drop_unclosed_bars(normalized, timeframe=Timeframe.D1, calendar=calendar, now=now)
    request = {
        "provider": provider.name,
        "symbol": symbol,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "interval": Timeframe.D1.value,
    }
    write_snapshot_entry(
        guarded,
        snapshot_dir,
        RetrievalRecord(now, request, calendar.name, provider_events=events),
    )
    return guarded


def ingest_csv(
    csv_path: Path,
    symbol: str,
    snapshot_dir: Path,
    adjustment_status: AdjustmentStatus,
    *,
    calendar: MarketCalendar,
    now: datetime,
) -> NormalizedMarketData:
    content = csv_path.read_bytes()
    raw = pd.read_csv(BytesIO(content))
    normalized = normalize_and_validate(
        raw,
        symbol=symbol,
        source="local_csv",
        adjustment_status=adjustment_status,
    )
    guarded = drop_unclosed_bars(normalized, timeframe=Timeframe.D1, calendar=calendar, now=now)
    request = {
        "path": csv_path.name,
        "sha256": hashlib.sha256(content).hexdigest(),
        "interval": Timeframe.D1.value,
    }
    write_snapshot_entry(guarded, snapshot_dir, RetrievalRecord(now, request, calendar.name))
    return guarded

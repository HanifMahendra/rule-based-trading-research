from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pandas as pd

from trading_agent.market_data.cache import write_cache
from trading_agent.market_data.calendars import MarketCalendar, Timeframe, drop_unclosed_bars
from trading_agent.market_data.models import AdjustmentStatus, NormalizedMarketData
from trading_agent.market_data.providers import HistoricalDataProvider
from trading_agent.market_data.validation import normalize_and_validate


def ingest_from_provider(
    provider: HistoricalDataProvider,
    symbol: str,
    start: date,
    end: date,
    data_dir: Path,
    *,
    calendar: MarketCalendar,
    now: datetime,
) -> NormalizedMarketData:
    raw = provider.fetch_daily(symbol, start, end)
    normalized = normalize_and_validate(
        raw,
        symbol=symbol,
        source=provider.name,
        adjustment_status=provider.adjustment_status,
    )
    guarded = drop_unclosed_bars(normalized, timeframe=Timeframe.D1, calendar=calendar, now=now)
    write_cache(guarded, data_dir)
    return guarded


def ingest_csv(
    csv_path: Path,
    symbol: str,
    data_dir: Path,
    adjustment_status: AdjustmentStatus,
    *,
    calendar: MarketCalendar,
    now: datetime,
) -> NormalizedMarketData:
    raw = pd.read_csv(csv_path)
    normalized = normalize_and_validate(
        raw,
        symbol=symbol,
        source="local_csv",
        adjustment_status=adjustment_status,
    )
    guarded = drop_unclosed_bars(normalized, timeframe=Timeframe.D1, calendar=calendar, now=now)
    write_cache(guarded, data_dir)
    return guarded

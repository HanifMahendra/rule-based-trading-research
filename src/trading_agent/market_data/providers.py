"""Historical data provider boundary and free Stooq implementation."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from io import StringIO
from typing import Protocol
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import pandas as pd

from trading_agent.market_data.models import AdjustmentStatus


class HistoricalDataProvider(Protocol):
    name: str
    adjustment_status: AdjustmentStatus

    def fetch_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame: ...


class StooqProvider:
    name = "stooq"
    adjustment_status = AdjustmentStatus.PROVIDER_ADJUSTED_UNVERIFIED
    endpoint = "https://stooq.com/q/d/l/"

    def fetch_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        params = urlencode(
            {
                "s": f"{symbol.lower()}.us",
                "d1": start.strftime("%Y%m%d"),
                "d2": end.strftime("%Y%m%d"),
                "i": "d",
            }
        )
        request = Request(
            f"{self.endpoint}?{params}",
            headers={"User-Agent": "SelfImprovingAITradingAgent/0.1 (research; paper-only)"},
        )
        with urlopen(request, timeout=30) as response:
            payload = response.read().decode("utf-8")
        if (
            not payload.strip()
            or payload.lstrip().startswith("No data")
            or "<html" in payload[:500].lower()
        ):
            raise ValueError(f"Stooq returned no daily data for {symbol}")
        frame = pd.read_csv(StringIO(payload))
        frame.columns = [str(column).lower() for column in frame.columns]
        return frame


class YahooChartProvider:
    """Yahoo chart-JSON adapter with consistent adjusted OHLC prices.

    This public endpoint has no uptime contract. Keeping it behind the provider protocol
    makes replacement straightforward. Adjustment factors are Yahoo's adjclose/raw-close
    ratio; split and dividend events are retained in DataFrame metadata for auditability.
    """

    name = "yahoo_chart"
    adjustment_status = AdjustmentStatus.ADJUSTED
    endpoint = "https://query1.finance.yahoo.com/v8/finance/chart"

    def fetch_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        if end < start:
            raise ValueError("end date must not precede start date")
        period1 = _utc_epoch(start)
        period2 = _utc_epoch(end + timedelta(days=1))
        params = urlencode(
            {
                "period1": period1,
                "period2": period2,
                "interval": "1d",
                "events": "div,splits",
            }
        )
        request = Request(
            f"{self.endpoint}/{quote(symbol.upper(), safe='')}?{params}",
            headers={"User-Agent": "SelfImprovingAITradingAgent/0.1 (research; paper-only)"},
        )
        with urlopen(request, timeout=30) as response:
            payload = json.load(response)

        chart = payload.get("chart", {})
        if chart.get("error"):
            raise ValueError(f"Yahoo returned an error for {symbol}: {chart['error']}")
        results = chart.get("result") or []
        if not results:
            raise ValueError(f"Yahoo returned no daily data for {symbol}")
        result = results[0]
        timestamps = result.get("timestamp") or []
        indicators = result.get("indicators") or {}
        quotes = indicators.get("quote") or []
        adjusted = indicators.get("adjclose") or []
        if not timestamps or not quotes or not adjusted:
            raise ValueError(f"Yahoo response is missing OHLCV fields for {symbol}")

        quote_values = quotes[0]
        raw_close = pd.Series(quote_values["close"], dtype="float64")
        adjusted_close = pd.Series(adjusted[0]["adjclose"], dtype="float64")
        factor = adjusted_close / raw_close
        frame = pd.DataFrame(
            {
                "timestamp": pd.to_datetime(timestamps, unit="s", utc=True),
                "open": pd.Series(quote_values["open"], dtype="float64") * factor,
                "high": pd.Series(quote_values["high"], dtype="float64") * factor,
                "low": pd.Series(quote_values["low"], dtype="float64") * factor,
                "close": adjusted_close,
                "volume": pd.Series(quote_values["volume"], dtype="Int64"),
            }
        )
        frame.attrs["corporate_actions"] = result.get("events", {})
        return frame


def _utc_epoch(value: date) -> int:
    return int(datetime.combine(value, time.min, tzinfo=UTC).timestamp())

from __future__ import annotations

import pandas as pd
import pytest

from trading_agent.market_data.models import AdjustmentStatus
from trading_agent.market_data.validation import MarketDataValidationError, normalize_and_validate


def raw_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Date": ["2024-01-02", "2024-01-03"],
            "Open": [100, 101],
            "High": [102, 103],
            "Low": [99, 100],
            "Close": [101, 102],
            "Volume": [1000, 1100],
        }
    )


def test_normalizes_schema_timestamp_and_symbol() -> None:
    result = normalize_and_validate(
        raw_frame(), symbol="aapl", source="fixture", adjustment_status=AdjustmentStatus.ADJUSTED
    )
    assert list(result.frame.columns) == [
        "symbol",
        "timestamp",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "source",
        "adjustment_status",
    ]
    assert result.frame["timestamp"].dt.tz is not None
    assert result.frame["symbol"].unique().tolist() == ["AAPL"]


def test_exact_duplicates_are_removed() -> None:
    frame = pd.concat([raw_frame(), raw_frame().iloc[[0]]], ignore_index=True)
    result = normalize_and_validate(
        frame, symbol="AAPL", source="fixture", adjustment_status=AdjustmentStatus.RAW
    )
    assert result.report.exact_duplicates_removed == 1
    assert len(result.frame) == 2


def test_conflicting_duplicates_fail() -> None:
    frame = pd.concat([raw_frame(), raw_frame().iloc[[0]]], ignore_index=True)
    frame["Close"] = frame["Close"].astype(float)
    frame.loc[2, "Close"] = 100.5
    with pytest.raises(MarketDataValidationError, match="Conflicting duplicate"):
        normalize_and_validate(
            frame, symbol="AAPL", source="fixture", adjustment_status=AdjustmentStatus.RAW
        )


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [("Low", 104, "OHLC"), ("Volume", -1, "non-negative"), ("Close", 0, "positive")],
)
def test_invalid_bars_fail(column: str, value: float, message: str) -> None:
    frame = raw_frame()
    frame.loc[0, column] = value
    with pytest.raises(MarketDataValidationError, match=message):
        normalize_and_validate(
            frame, symbol="AAPL", source="fixture", adjustment_status=AdjustmentStatus.RAW
        )


def test_missing_weekdays_are_reported_not_filled() -> None:
    frame = raw_frame()
    frame.loc[1, "Date"] = "2024-01-05"
    result = normalize_and_validate(
        frame, symbol="AAPL", source="fixture", adjustment_status=AdjustmentStatus.RAW
    )
    assert [value.date().isoformat() for value in result.report.missing_weekdays] == [
        "2024-01-03",
        "2024-01-04",
    ]
    assert len(result.frame) == 2


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ("symbol", "Invalid symbol"),
        ("source", "source must be non-empty"),
        ("columns", "Missing required columns"),
        ("parse", "Unable to parse"),
        ("null", "Null values"),
        ("fraction", "whole units"),
    ],
)
def test_validation_error_paths(change: str, message: str) -> None:
    frame = pd.DataFrame(
        {
            "date": ["2024-01-02", "2024-01-03"],
            "open": [10.0, 10.0],
            "high": [11.0, 11.0],
            "low": [9.0, 9.0],
            "close": [10.5, 10.5],
            "volume": [100, 100],
        }
    )
    symbol, source = "SPY", "fixture"
    if change == "symbol":
        symbol = "bad symbol!"
    elif change == "source":
        source = " "
    elif change == "columns":
        frame = frame.drop(columns="volume")
    elif change == "parse":
        frame["open"] = ["x", "y"]
    elif change == "null":
        frame.loc[0, "close"] = None
    else:
        frame["volume"] = [100.5, 100]
    with pytest.raises(MarketDataValidationError, match=message):
        normalize_and_validate(
            frame, symbol=symbol, source=source, adjustment_status=AdjustmentStatus.ADJUSTED
        )

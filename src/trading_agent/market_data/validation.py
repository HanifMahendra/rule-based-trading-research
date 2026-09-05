"""Provider-neutral normalization and fail-fast OHLCV validation."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from trading_agent.market_data.models import (
    AdjustmentStatus,
    NormalizedMarketData,
    ValidationReport,
)

REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close", "volume")
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")


class MarketDataValidationError(ValueError):
    pass


def normalize_and_validate(
    frame: pd.DataFrame,
    *,
    symbol: str,
    source: str,
    adjustment_status: AdjustmentStatus,
) -> NormalizedMarketData:
    normalized_symbol = symbol.strip().upper()
    if not SYMBOL_PATTERN.fullmatch(normalized_symbol):
        raise MarketDataValidationError(f"Invalid symbol: {symbol!r}")
    if not source.strip():
        raise MarketDataValidationError("source must be non-empty")

    work = frame.copy()
    work.columns = [str(column).strip().lower() for column in work.columns]
    if "date" in work.columns and "timestamp" not in work.columns:
        work = work.rename(columns={"date": "timestamp"})
    missing_columns = set(REQUIRED_COLUMNS).difference(work.columns)
    if missing_columns:
        raise MarketDataValidationError(f"Missing required columns: {sorted(missing_columns)}")

    input_rows = len(work)
    work = work.loc[:, REQUIRED_COLUMNS]
    try:
        work["timestamp"] = pd.to_datetime(
            work["timestamp"], utc=True, errors="raise"
        ).dt.normalize()
        for column in ("open", "high", "low", "close", "volume"):
            work[column] = pd.to_numeric(work[column], errors="raise")
    except (TypeError, ValueError) as exc:
        raise MarketDataValidationError(f"Unable to parse OHLCV data: {exc}") from exc

    if work.isna().any().any():
        bad = work.columns[work.isna().any()].tolist()
        raise MarketDataValidationError(f"Null values are not allowed in: {bad}")

    values = work[["open", "high", "low", "close", "volume"]].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise MarketDataValidationError("OHLCV values must be finite")
    if (work[["open", "high", "low", "close"]] <= 0).any().any():
        raise MarketDataValidationError("Prices must be strictly positive")
    if (work["volume"] < 0).any():
        raise MarketDataValidationError("Volume must be non-negative")
    if not np.equal(work["volume"], np.floor(work["volume"])).all():
        raise MarketDataValidationError("Volume must contain whole units")

    duplicate_mask = work.duplicated(subset=["timestamp"], keep=False)
    conflicting_dates: list[str] = []
    if duplicate_mask.any():
        duplicates = work.loc[duplicate_mask]
        for timestamp, group in duplicates.groupby("timestamp"):
            if len(group.drop_duplicates()) > 1:
                conflicting_dates.append(str(timestamp))
    if conflicting_dates:
        raise MarketDataValidationError(
            f"Conflicting duplicate bars for timestamps: {conflicting_dates}"
        )
    before_dedup = len(work)
    work = work.drop_duplicates().sort_values("timestamp").reset_index(drop=True)
    exact_duplicates_removed = before_dedup - len(work)

    invalid_range = (work["low"] > work[["open", "close"]].min(axis=1)) | (
        work["high"] < work[["open", "close"]].max(axis=1)
    ) | (work["low"] > work["high"])
    if invalid_range.any():
        dates = work.loc[invalid_range, "timestamp"].astype(str).tolist()
        raise MarketDataValidationError(f"OHLC price relationship invalid at: {dates}")

    work["volume"] = work["volume"].astype("int64")
    work.insert(0, "symbol", normalized_symbol)
    work["source"] = source.strip().lower()
    work["adjustment_status"] = adjustment_status.value

    missing_weekdays: tuple[pd.Timestamp, ...] = ()
    if len(work) >= 2:
        expected = pd.date_range(
            work["timestamp"].iloc[0], work["timestamp"].iloc[-1], freq="B", tz="UTC"
        )
        actual = pd.DatetimeIndex(work["timestamp"])
        missing_weekdays = tuple(expected.difference(actual))

    report = ValidationReport(
        symbol=normalized_symbol,
        source=source.strip().lower(),
        input_rows=input_rows,
        output_rows=len(work),
        exact_duplicates_removed=exact_duplicates_removed,
        missing_weekdays=missing_weekdays,
        adjustment_status=adjustment_status,
    )
    return NormalizedMarketData(frame=work, report=report)

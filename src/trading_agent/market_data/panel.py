"""Aligned, validated multi-symbol panels shared by backtesting and ML research."""

from __future__ import annotations

import pandas as pd

from trading_agent.market_data.models import AdjustmentStatus
from trading_agent.market_data.validation import normalize_and_validate


def prepare_bars(frame: pd.DataFrame) -> pd.DataFrame:
    """Reject ambiguous sessions/provenance; retain only validated raw inputs."""
    required = {
        "symbol",
        "timestamp",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "source",
        "adjustment_status",
    }
    if not frame.columns.is_unique or not required.issubset(frame.columns) or frame.empty:
        raise ValueError("Nonempty uniquely named OHLCV and provenance columns required")
    if frame[list(required)].isna().any().any():
        raise ValueError("Null market input")
    if set(frame["adjustment_status"]) != {"adjusted"}:
        raise ValueError("Only explicitly adjusted synthetic prices are supported")
    timestamps = pd.DatetimeIndex(frame["timestamp"])
    if str(timestamps.tz) != "UTC" or not timestamps.equals(timestamps.normalize()):
        raise ValueError("Session labels must be UTC midnight")
    if frame.duplicated(["symbol", "timestamp"]).any():
        raise ValueError("Duplicate symbol/session")
    groups: list[pd.DataFrame] = []
    sessions: tuple[pd.Timestamp, ...] | None = None
    for symbol, group in frame.groupby("symbol", sort=True):
        if not isinstance(symbol, str) or group["source"].nunique() != 1:
            raise ValueError("Each symbol requires one source")
        normalized = normalize_and_validate(
            group,
            symbol=symbol,
            source=str(group["source"].iloc[0]),
            adjustment_status=AdjustmentStatus.ADJUSTED,
        ).frame
        if normalized["symbol"].iloc[0] != symbol:
            raise ValueError("Symbols must already be canonical uppercase tickers")
        current = tuple(normalized["timestamp"])
        if sessions is not None and current != sessions:
            raise ValueError("Asynchronous panel: missing session bars; no stale marks allowed")
        sessions = current
        groups.append(normalized)
    return (
        pd.concat(groups, ignore_index=True)
        .sort_values(["timestamp", "symbol"])
        .reset_index(drop=True)
    )

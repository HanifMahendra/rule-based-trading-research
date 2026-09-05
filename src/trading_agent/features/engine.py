"""Close-bar features using only current and past rows."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class FeatureConfig:
    short_window: int = 5
    medium_window: int = 20
    long_window: int = 50
    rsi_window: int = 14
    atr_window: int = 14
    volatility_window: int = 20
    annualization_factor: int = 252

    def __post_init__(self) -> None:
        values = vars(self)
        if any(value <= 0 for value in values.values()):
            raise ValueError("All feature configuration values must be positive")


def build_features(frame: pd.DataFrame, config: FeatureConfig | None = None) -> pd.DataFrame:
    """Return a new chronologically sorted frame with close-of-bar features.

    Each output at row t is a function only of inputs at rows <= t. Values without a
    complete required history stay NaN; they are never backfilled.
    """

    cfg = config or FeatureConfig()
    required = {"symbol", "timestamp", "open", "high", "low", "close", "volume"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"Missing required feature inputs: {sorted(missing)}")

    work = frame.copy().sort_values(["symbol", "timestamp"]).reset_index(drop=True)
    if work.duplicated(["symbol", "timestamp"]).any():
        raise ValueError("Feature input contains duplicate symbol/timestamp rows")

    groups: list[pd.DataFrame] = []
    for _, group in work.groupby("symbol", sort=False):
        groups.append(_features_for_symbol(group.copy(), cfg))
    return pd.concat(groups, ignore_index=True) if groups else work


def _features_for_symbol(group: pd.DataFrame, cfg: FeatureConfig) -> pd.DataFrame:
    close = group["close"].astype(float)
    high = group["high"].astype(float)
    low = group["low"].astype(float)
    volume = group["volume"].astype(float)

    daily_return = close.pct_change(fill_method=None)
    group["return_1d"] = daily_return
    group[f"return_{cfg.short_window}d"] = close.pct_change(cfg.short_window, fill_method=None)
    group[f"return_{cfg.medium_window}d"] = close.pct_change(cfg.medium_window, fill_method=None)

    for window in (cfg.short_window, cfg.medium_window, cfg.long_window):
        average = close.rolling(window=window, min_periods=window).mean()
        group[f"sma_{window}"] = average
        group[f"distance_sma_{window}"] = close / average - 1.0

    group[f"momentum_{cfg.medium_window}"] = close / close.shift(cfg.medium_window) - 1.0

    change = close.diff()
    gain = change.clip(lower=0)
    loss = -change.clip(upper=0)
    average_gain = gain.ewm(
        alpha=1 / cfg.rsi_window, adjust=False, min_periods=cfg.rsi_window
    ).mean()
    average_loss = loss.ewm(
        alpha=1 / cfg.rsi_window, adjust=False, min_periods=cfg.rsi_window
    ).mean()
    relative_strength = average_gain / average_loss
    rsi = 100 - (100 / (1 + relative_strength))
    group[f"rsi_{cfg.rsi_window}"] = rsi.mask(
        (average_loss == 0) & (average_gain > 0), 100.0
    ).mask((average_loss == 0) & (average_gain == 0), 50.0)

    ema_12 = close.ewm(span=12, adjust=False, min_periods=12).mean()
    ema_26 = close.ewm(span=26, adjust=False, min_periods=26).mean()
    macd = ema_12 - ema_26
    group["macd"] = macd
    group["macd_signal"] = macd.ewm(span=9, adjust=False, min_periods=9).mean()
    group["macd_histogram"] = group["macd"] - group["macd_signal"]

    previous_close = close.shift(1)
    true_range = pd.concat(
        [high - low, (high - previous_close).abs(), (low - previous_close).abs()], axis=1
    ).max(axis=1)
    group[f"atr_{cfg.atr_window}"] = true_range.rolling(
        cfg.atr_window, min_periods=cfg.atr_window
    ).mean()
    group[f"volatility_{cfg.volatility_window}"] = (
        daily_return.rolling(cfg.volatility_window, min_periods=cfg.volatility_window).std(ddof=1)
        * np.sqrt(cfg.annualization_factor)
    )
    group["volume_change_1d"] = volume.pct_change(fill_method=None)
    return group

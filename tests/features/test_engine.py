from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from trading_agent.features import FeatureConfig, build_features


def test_known_return_and_sma_values(daily_bars: pd.DataFrame) -> None:
    result = build_features(daily_bars)
    expected_return = daily_bars.loc[1, "close"] / daily_bars.loc[0, "close"] - 1
    assert result.loc[1, "return_1d"] == pytest.approx(expected_return)
    assert result.loc[3, "sma_5"] != result.loc[3, "sma_5"]  # NaN before warm-up
    assert result.loc[4, "sma_5"] == pytest.approx(daily_bars.loc[:4, "close"].mean())


def test_future_mutation_cannot_change_past_features(daily_bars: pd.DataFrame) -> None:
    split = 79
    original = build_features(daily_bars)
    mutated = daily_bars.copy()
    mutated.loc[split + 1 :, ["open", "high", "low", "close"]] *= 25
    mutated.loc[split + 1 :, "volume"] *= 40
    changed = build_features(mutated)
    feature_columns = [column for column in original if column not in daily_bars.columns]
    assert_frame_equal(
        original.loc[:split, feature_columns],
        changed.loc[:split, feature_columns],
        check_exact=True,
    )


def test_symbols_are_calculated_independently(daily_bars: pd.DataFrame) -> None:
    second = daily_bars.copy()
    second["symbol"] = "MSFT"
    second[["open", "high", "low", "close"]] *= 5
    combined = pd.concat([second, daily_bars], ignore_index=True).sample(frac=1, random_state=7)
    result = build_features(combined)
    aapl = result[result["symbol"] == "AAPL"].reset_index(drop=True)
    expected = build_features(daily_bars)
    assert_frame_equal(aapl, expected)


def test_atr_uses_previous_close_for_gaps() -> None:
    config = FeatureConfig(atr_window=2)
    frame = pd.DataFrame(
        {
            "symbol": ["SPY"] * 3,
            "timestamp": pd.date_range("2024-01-01", periods=3, tz="UTC"),
            "open": [10, 15, 16], "high": [11, 16, 17], "low": [9, 14, 15],
            "close": [10, 15, 16], "volume": [100, 100, 100],
        }
    )
    result = build_features(frame, config)
    # True ranges are 2 (first bar) and 6 (gap from prior close), then rolling mean = 4.
    assert result.loc[1, "atr_2"] == pytest.approx(4.0)


def test_no_infinities_on_flat_prices(daily_bars: pd.DataFrame) -> None:
    flat = daily_bars.copy()
    flat[["open", "high", "low", "close"]] = 100.0
    result = build_features(flat)
    numeric = result.select_dtypes(include=[np.number]).to_numpy()
    assert not np.isinf(numeric).any()

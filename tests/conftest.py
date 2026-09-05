from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def daily_bars() -> pd.DataFrame:
    count = 120
    timestamps = pd.date_range("2023-01-02", periods=count, freq="B", tz="UTC")
    close = 100 + np.arange(count, dtype=float) * 0.2 + np.sin(np.arange(count) / 4)
    return pd.DataFrame(
        {
            "symbol": "AAPL",
            "timestamp": timestamps,
            "open": close - 0.1,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": 1_000_000 + np.arange(count) * 1_000,
            "source": "test",
            "adjustment_status": "adjusted",
        }
    )

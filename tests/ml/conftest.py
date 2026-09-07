import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def ml_bars() -> pd.DataFrame:
    rng = np.random.default_rng(23)
    dates = pd.bdate_range("2020-01-01", periods=280, tz="UTC")
    groups = []
    for symbol in ("AAPL", "MSFT"):
        close = 100 * np.exp(np.cumsum(rng.normal(0, 0.012, len(dates))))
        groups.append(
            pd.DataFrame(
                {
                    "symbol": symbol,
                    "timestamp": dates,
                    "open": close,
                    "high": close * 1.01,
                    "low": close * 0.99,
                    "close": close,
                    "volume": 10000,
                    "source": "fixture",
                    "adjustment_status": "adjusted",
                }
            )
        )
    return pd.concat(groups, ignore_index=True)

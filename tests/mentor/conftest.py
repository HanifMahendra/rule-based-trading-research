from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trading_agent.market_data.calendars import metals_calendar

BarFactory = Callable[[str, str], pd.DataFrame]


def open_session_bars(start: str, end: str) -> pd.DataFrame:
    """Deterministic 5M bars for every slot in [start, end) UTC that the metals calendar opens."""
    calendar = metals_calendar()
    slots = pd.date_range(start, end, freq="5min", tz="UTC", inclusive="left")
    slots = slots[[calendar.is_open(slot) for slot in slots]]
    base = 2000.0 + np.arange(len(slots)) * 0.01
    return pd.DataFrame(
        {
            "timestamp": slots,
            "open": base,
            "high": base + 0.02,
            "low": base - 0.02,
            "close": base + 0.005,
            "volume": 10.0 + np.arange(len(slots)) % 5,
        }
    )


def write_csv(bars: pd.DataFrame, path: Path) -> Path:
    """Write bars as a CSV with naive UTC timestamps, as the Dukascopy export provides."""
    rendered = bars.copy()
    rendered["timestamp"] = rendered["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    rendered.to_csv(path, index=False)
    return path


@pytest.fixture
def bars() -> BarFactory:
    return open_session_bars


@pytest.fixture
def csv_writer() -> Callable[[pd.DataFrame, Path], Path]:
    return write_csv

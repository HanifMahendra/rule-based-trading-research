from __future__ import annotations

import gzip
from pathlib import Path

import pandas as pd
import pytest

from trading_agent.market_data.cache import read_cache, write_cache
from trading_agent.market_data.models import AdjustmentStatus
from trading_agent.market_data.validation import normalize_and_validate


def test_cache_round_trip_and_checksum(tmp_path: Path) -> None:
    normalized = normalize_and_validate(
        pd.DataFrame(
            {
                "date": ["2024-01-02"], "open": [10], "high": [11], "low": [9],
                "close": [10.5], "volume": [100],
            }
        ),
        symbol="SPY",
        source="fixture",
        adjustment_status=AdjustmentStatus.ADJUSTED,
    )
    data_path, manifest_path = write_cache(normalized, tmp_path)
    assert data_path.exists() and manifest_path.exists()
    restored = read_cache(data_path)
    assert restored.loc[0, "symbol"] == "SPY"

    with gzip.open(data_path, "wb") as handle:
        handle.write(b"tampered")
    with pytest.raises(ValueError, match="checksum"):
        read_cache(data_path)

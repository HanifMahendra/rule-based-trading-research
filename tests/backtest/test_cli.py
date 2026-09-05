import json
from pathlib import Path

import pandas as pd
import pytest

from trading_agent.cli import main
from trading_agent.market_data.cache import write_cache
from trading_agent.market_data.models import AdjustmentStatus
from trading_agent.market_data.validation import normalize_and_validate


def test_cli_writes_audited_comparison_and_refuses_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-02", periods=3, tz="UTC"),
            "open": [10, 10, 10],
            "high": [10, 10, 10],
            "low": [10, 10, 10],
            "close": [10, 10, 10],
            "volume": [100, 100, 100],
        }
    )
    dataset = normalize_and_validate(
        raw, symbol="AAPL", source="test", adjustment_status=AdjustmentStatus.ADJUSTED
    )
    data_path, _ = write_cache(dataset, tmp_path)
    output = tmp_path / "report.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "sia",
            "backtest",
            "--cache-dir",
            str(data_path.parent),
            "--output",
            str(output),
            "--price-mode",
            "synthetic_adjusted",
        ],
    )
    main()
    assert len(json.loads(output.read_text())["runs"]) == 4
    with pytest.raises(FileExistsError):
        main()

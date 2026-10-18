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


def test_cli_suite_v2_writes_distributions_and_experiment_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dates = pd.bdate_range("2024-01-02", periods=60, tz="UTC")
    for offset, symbol in enumerate(("AAA", "SPY")):
        close = [100 + offset + (i % 7) for i in range(60)]
        raw = pd.DataFrame(
            {
                "timestamp": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": 100,
            }
        )
        data_path, _ = write_cache(
            normalize_and_validate(
                raw, symbol=symbol, source="test", adjustment_status=AdjustmentStatus.ADJUSTED
            ),
            tmp_path,
        )
    output, log = tmp_path / "v2.json", tmp_path / "log.jsonl"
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
            "--suite",
            "v2",
            "--seeds",
            "2",
            "--workers",
            "1",
            "--no-audit",
            "--experiment-log",
            str(log),
        ],
    )
    main()
    report = json.loads(output.read_text())
    assert report["suite"] == "baselines-v2" and len(report["runs"]) == 9
    assert len(log.read_text().splitlines()) == 9

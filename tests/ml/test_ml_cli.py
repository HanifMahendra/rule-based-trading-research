import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from trading_agent.cli import main
from trading_agent.governance import DatasetUseDenied
from trading_agent.market_data.cache import write_cache
from trading_agent.market_data.models import AdjustmentStatus
from trading_agent.market_data.validation import normalize_and_validate
from trading_agent.ml.data import Fold, load_examples


def test_cli_training_eligibility_and_cache_preservation(
    ml_bars: pd.DataFrame, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths: list[Path] = []
    for symbol, group in ml_bars.groupby("symbol"):
        path, manifest = write_cache(
            normalize_and_validate(
                group,
                symbol=str(symbol),
                source="test",
                adjustment_status=AdjustmentStatus.ADJUSTED,
            ),
            tmp_path,
        )
        paths.extend([path, manifest])
    before = {path: path.read_bytes() for path in paths}
    cache_dir = paths[0].parent
    examples = load_examples(cache_dir)
    assert len(examples.evidence.parent_hashes) == 2
    monkeypatch.setattr(
        "sys.argv",
        [
            "sia",
            "dataset-eligibility",
            "--cache-dir",
            str(cache_dir),
            "--use",
            "CHAMPION_PROMOTION",
        ],
    )
    with pytest.raises(DatasetUseDenied):
        main()
    monkeypatch.setattr(
        "sys.argv",
        ["sia", "dataset-eligibility", "--cache-dir", str(cache_dir), "--use", "RESEARCH_TRAINING"],
    )
    main()
    denied = tmp_path / "denied"
    monkeypatch.setattr(
        "sys.argv",
        [
            "sia",
            "ml-research",
            "--cache-dir",
            str(cache_dir),
            "--output-dir",
            str(denied),
            "--use",
            "PRODUCTION_VALIDATION",
        ],
    )
    with pytest.raises(DatasetUseDenied):
        main()
    assert not denied.exists()
    fold = Fold(date(2020, 1, 1), date(2020, 8, 31), date(2020, 9, 1), date(2020, 12, 31))
    monkeypatch.setattr("trading_agent.ml.data.development_folds", lambda: (fold,))
    output = tmp_path / "actual"
    monkeypatch.setattr(
        "sys.argv",
        ["sia", "ml-research", "--cache-dir", str(cache_dir), "--output-dir", str(output)],
    )
    main()
    report = json.loads((output / "report.json").read_text())
    assert report["status"] == "SUCCEEDED" and len(report["runs"]) == 3
    assert all(run["validation_tier"] == "RESEARCH_ONLY" for run in report["runs"])
    assert before == {path: path.read_bytes() for path in paths}

import json
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from trading_agent.governance import (
    RESEARCH_USES,
    DatasetEvidence,
    DatasetTier,
    DatasetUseDenied,
    DataUse,
    require_data_use,
)
from trading_agent.market_data.cache import read_cache, write_cache
from trading_agent.market_data.models import AdjustmentStatus
from trading_agent.market_data.validation import normalize_and_validate


@pytest.mark.parametrize("use", [use for use in DataUse if use not in RESEARCH_USES])
def test_every_protected_use_denies_research_and_forged_certified_tier(use: DataUse) -> None:
    evidence = DatasetEvidence("a" * 64)
    with pytest.raises(DatasetUseDenied, match="RESEARCH_ONLY"):
        require_data_use(evidence, use)
    with pytest.raises(DatasetUseDenied, match="verifier is unavailable"):
        require_data_use(
            replace(evidence, validation_tier=DatasetTier.POINT_IN_TIME_CERTIFIED), use
        )
    with pytest.raises(DatasetUseDenied):
        require_data_use(None, use)


@pytest.mark.parametrize("use", list(RESEARCH_USES))
def test_research_is_explicitly_allowed(use: DataUse) -> None:
    require_data_use(DatasetEvidence("a" * 64), use)


def test_unknown_evidence_or_use_fails() -> None:
    with pytest.raises(DatasetUseDenied):
        require_data_use(DatasetEvidence("a" * 64), "RESEARCH_TRAINING")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        DatasetEvidence("bad-hash")
    with pytest.raises(ValueError):
        DatasetEvidence("a" * 64, "CERTIFIED")  # type: ignore[arg-type]


def test_cache_legacy_default_new_metadata_and_forged_tier(tmp_path: Path) -> None:
    frame = pd.DataFrame(
        {
            "date": ["2024-01-02"],
            "open": [10],
            "high": [10],
            "low": [10],
            "close": [10],
            "volume": [1],
        }
    )
    data, manifest = write_cache(
        normalize_and_validate(
            frame, symbol="AAPL", source="test", adjustment_status=AdjustmentStatus.ADJUSTED
        ),
        tmp_path,
    )
    metadata = json.loads(manifest.read_text())
    assert metadata["validation_tier"] == "RESEARCH_ONLY"
    assert read_cache(data).attrs["validation_tier"] == "RESEARCH_ONLY"
    del metadata["validation_tier"]
    manifest.write_text(json.dumps(metadata))
    assert read_cache(data).attrs["validation_tier"] == "RESEARCH_ONLY"
    for tier in [None, "unknown", "POINT_IN_TIME_CERTIFIED"]:
        metadata["validation_tier"] = tier
        manifest.write_text(json.dumps(metadata))
        with pytest.raises(DatasetUseDenied):
            read_cache(data)


def test_backtest_guard_runs_before_strategy_and_cannot_claim_eligibility(
    daily_bars: pd.DataFrame,
) -> None:
    from trading_agent.backtest.engine import run_backtest

    def forbidden_callback(*args: object) -> list[object]:
        raise AssertionError("Protected execution must never reach strategy")

    with pytest.raises(DatasetUseDenied):
        run_backtest(
            daily_bars,
            forbidden_callback,
            price_mode="synthetic_adjusted",  # type: ignore[arg-type]
            use=DataUse.PRODUCTION_VALIDATION,
        )
    result = run_backtest(
        daily_bars, lambda history, portfolio: [], price_mode="synthetic_adjusted"
    )
    with pytest.raises(DatasetUseDenied):
        result.require_use(DataUse.CHAMPION_PROMOTION)
    with pytest.raises(ValueError):
        replace(result, production_validation_eligible=True)

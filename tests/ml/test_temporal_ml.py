from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from trading_agent.governance import DatasetTier
from trading_agent.ml.data import (
    FEATURE_COLUMNS,
    Fold,
    LabelSpec,
    build_examples,
    research_features,
    split_examples,
    validate_folds,
)

FOLD = Fold(date(2020, 1, 1), date(2020, 8, 31), date(2020, 9, 1), date(2020, 12, 31))


def test_labels_are_symbol_local_and_tails_remain_unlabeled(ml_bars: pd.DataFrame) -> None:
    examples = build_examples(ml_bars)
    for symbol, raw in ml_bars.groupby("symbol"):
        rows = examples.rows.loc[examples.rows.symbol == symbol]
        first = rows.iloc[0]
        loc = raw.reset_index(drop=True)
        index = loc.index[loc.timestamp == first.feature_time][0]
        future_return = loc.close.iloc[index + 5] / loc.close.iloc[index] - 1
        assert first.label_end == loc.timestamp.iloc[index + 5]
        assert first.label == (0 if future_return < -0.01 else 2 if future_return > 0.01 else 1)
        assert rows.tail(5).label.isna().all()
        assert rows.tail(5).label_end.isna().all()
    assert examples.invalid_feature_rows == 98  # 49 warm-up observations per asset
    assert examples.evidence.validation_tier is DatasetTier.RESEARCH_ONLY
    assert "label" not in FEATURE_COLUMNS and "label_end" not in FEATURE_COLUMNS


@pytest.mark.parametrize("next_price,expected", [(101, 1), (99, 1), (101.01, 2), (98.99, 0)])
def test_neutral_band_includes_exact_boundaries(next_price: float, expected: int) -> None:
    close = np.full(70, 100.0)
    close[56] = next_price
    bars = pd.DataFrame(
        {
            "symbol": "AAPL",
            "timestamp": pd.bdate_range("2020-01-01", periods=70, tz="UTC"),
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1,
            "source": "test",
            "adjustment_status": "adjusted",
        }
    )
    rows = build_examples(bars, LabelSpec(horizon=1)).rows
    assert rows.loc[rows.feature_time == bars.timestamp.iloc[55], "label"].iloc[0] == expected


def test_purge_uses_label_availability_and_whole_panel_sessions(ml_bars: pd.DataFrame) -> None:
    examples = build_examples(ml_bars)
    parts = split_examples(examples, FOLD)
    assert parts.purged_train_rows == parts.purged_test_rows == 10
    assert parts.train.label_end.max() <= pd.Timestamp(FOLD.train_end, tz="UTC")
    assert parts.test.label_end.max() <= pd.Timestamp(FOLD.test_end, tz="UTC")
    assert parts.train.feature_time.max() < parts.test.feature_time.min()
    assert set(parts.train.feature_time).isdisjoint(set(parts.test.feature_time))
    assert set(parts.train.groupby("feature_time").symbol.nunique()) == {2}
    assert set(parts.test.groupby("feature_time").symbol.nunique()) == {2}


def test_future_mutation_does_not_change_train_features_or_labels(ml_bars: pd.DataFrame) -> None:
    original = build_examples(ml_bars)
    changed = ml_bars.copy()
    changed.loc[
        changed.timestamp > pd.Timestamp(FOLD.train_end, tz="UTC"), ["open", "high", "low", "close"]
    ] *= 20
    modified = build_examples(changed)
    assert_frame_equal(split_examples(original, FOLD).train, split_examples(modified, FOLD).train)
    cutoff = pd.Timestamp("2020-10-01", tz="UTC")
    full = research_features(ml_bars)
    prefix = research_features(ml_bars.loc[ml_bars.timestamp <= cutoff])
    assert_frame_equal(
        full.loc[full.timestamp <= cutoff, ["symbol", "timestamp", *FEATURE_COLUMNS]].reset_index(
            drop=True
        ),
        prefix.loc[:, ["symbol", "timestamp", *FEATURE_COLUMNS]].reset_index(drop=True),
    )


def test_row_shuffle_and_extra_future_columns_are_ignored(ml_bars: pd.DataFrame) -> None:
    original = build_examples(ml_bars)
    shuffled = ml_bars.sample(frac=1, random_state=9).copy()
    shuffled["tomorrow_label"] = 12345
    changed = build_examples(shuffled)
    assert_frame_equal(original.rows, changed.rows)
    assert original.evidence == changed.evidence


def test_overlap_empty_and_invalid_label_timing_rejected(ml_bars: pd.DataFrame) -> None:
    with pytest.raises(ValueError):
        Fold(date(2020, 1, 1), date(2020, 9, 1), date(2020, 9, 1), date(2020, 12, 31))
    with pytest.raises(ValueError):
        validate_folds((FOLD, FOLD))
    with pytest.raises(ValueError):
        validate_folds(())
    examples = build_examples(ml_bars)
    broken = examples.rows.copy()
    broken["label_end"] = broken.feature_time
    with pytest.raises(ValueError, match="available after"):
        split_examples(replace(examples, rows=broken), FOLD)
    with pytest.raises(ValueError, match="no eligible"):
        split_examples(
            examples, Fold(date(2010, 1, 1), date(2011, 1, 1), date(2012, 1, 1), date(2013, 1, 1))
        )


@pytest.mark.parametrize(
    "kwargs",
    [{"horizon": 0}, {"horizon": True}, {"neutral_band": float("nan")}, {"neutral_band": 1.0}],
)
def test_invalid_label_parameters(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        LabelSpec(**kwargs)  # type: ignore[arg-type]

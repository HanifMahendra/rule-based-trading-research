"""Causal research feature/label interfaces and purged whole-session splits."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd

from trading_agent.features import build_features
from trading_agent.governance import DatasetEvidence, DatasetTier
from trading_agent.market_data.cache import read_cache
from trading_agent.market_data.panel import prepare_bars

FEATURE_VERSION = "research-dimensionless-v1"
FEATURE_COLUMNS = (
    "return_1d",
    "return_5d",
    "return_20d",
    "distance_sma_5",
    "distance_sma_20",
    "distance_sma_50",
    "rsi_14",
    "macd_ratio",
    "macd_signal_ratio",
    "macd_histogram_ratio",
    "atr_ratio",
    "volatility_20",
)


def frame_hash(frame: pd.DataFrame) -> str:
    return hashlib.sha256(frame.to_csv(index=False, lineterminator="\n").encode()).hexdigest()


@dataclass(frozen=True)
class LabelSpec:
    horizon: int = 5
    neutral_band: float = 0.01

    def __post_init__(self) -> None:
        if isinstance(self.horizon, bool) or not isinstance(self.horizon, int) or self.horizon < 1:
            raise ValueError("Horizon must be a positive integer")
        if not np.isfinite(self.neutral_band) or not 0 < self.neutral_band < 1:
            raise ValueError("Neutral band must be finite and between zero and one")


@dataclass(frozen=True)
class Examples:
    rows: pd.DataFrame
    evidence: DatasetEvidence
    labels: LabelSpec
    input_rows: int
    invalid_feature_rows: int

    def __post_init__(self) -> None:
        if self.evidence.validation_tier != DatasetTier.RESEARCH_ONLY:
            raise ValueError("This interface constructs research-only examples")


def research_features(bars: pd.DataFrame) -> pd.DataFrame:
    return _research_features(prepare_bars(bars))


def _research_features(prepared: pd.DataFrame) -> pd.DataFrame:
    features = build_features(prepared)
    for source, target in [
        ("macd", "macd_ratio"),
        ("macd_signal", "macd_signal_ratio"),
        ("macd_histogram", "macd_histogram_ratio"),
        ("atr_14", "atr_ratio"),
    ]:
        features[target] = features[source] / features["close"]
    return features


def build_examples(
    bars: pd.DataFrame, labels: LabelSpec | None = None, *, parent_hashes: tuple[str, ...] = ()
) -> Examples:
    spec = labels or LabelSpec()
    normalized = prepare_bars(bars)
    features = _research_features(normalized)  # validated once
    future_close = features.groupby("symbol")["close"].shift(-spec.horizon)
    label_end = features.groupby("symbol")["timestamp"].shift(-spec.horizon)
    returns = future_close / features["close"] - 1
    rows = features.loc[:, ["symbol", "timestamp", *FEATURE_COLUMNS]].copy()
    rows = rows.rename(columns={"timestamp": "feature_time"})
    rows["information_phase"] = "CLOSE"
    rows["label_end"] = label_end
    rows["label"] = pd.Series(
        np.select(
            [
                (returns < -spec.neutral_band)
                & ~np.isclose(returns, -spec.neutral_band, atol=1e-12, rtol=0),
                (returns > spec.neutral_band)
                & ~np.isclose(returns, spec.neutral_band, atol=1e-12, rtol=0),
            ],
            [0, 2],
            default=1,
        ),
        index=rows.index,
        dtype="Int64",
    )
    rows.loc[label_end.isna(), "label"] = pd.NA
    valid = np.isfinite(rows[list(FEATURE_COLUMNS)].to_numpy(dtype=float)).all(axis=1)
    rows = rows.loc[valid].sort_values(["feature_time", "symbol"]).reset_index(drop=True)
    return Examples(
        rows,
        DatasetEvidence(frame_hash(normalized), parent_hashes=parent_hashes),
        spec,
        len(normalized),
        int((~valid).sum()),
    )


def load_examples(cache_dir: Path, labels: LabelSpec | None = None) -> Examples:
    paths = sorted(cache_dir.glob("*.csv.gz"))
    if not paths:
        raise ValueError("No checksummed cache files found")
    frames = [read_cache(path) for path in paths]
    parents = tuple(str(frame.attrs["source_content_sha256"]) for frame in frames)
    return build_examples(pd.concat(frames, ignore_index=True), labels, parent_hashes=parents)


@dataclass(frozen=True)
class Fold:
    train_start: date
    train_end: date
    test_start: date
    test_end: date

    def __post_init__(self) -> None:
        if any(
            not isinstance(value, date) or isinstance(value, datetime)
            for value in (self.train_start, self.train_end, self.test_start, self.test_end)
        ):
            raise ValueError("Fold boundaries require dates")
        if not self.train_start <= self.train_end < self.test_start <= self.test_end:
            raise ValueError("Fold must have ordered, disjoint train and test windows")


@dataclass(frozen=True)
class FoldRows:
    train: pd.DataFrame
    test: pd.DataFrame
    purged_train_rows: int
    purged_test_rows: int


def split_examples(examples: Examples, fold: Fold) -> FoldRows:
    rows = examples.rows
    if rows.duplicated(["symbol", "feature_time"]).any():
        raise ValueError("Duplicate feature/session examples")
    if (
        rows.loc[rows.label_end.notna(), "label_end"]
        <= rows.loc[rows.label_end.notna(), "feature_time"]
    ).any():
        raise ValueError("Labels must become available after their feature session")

    def ts(value: date) -> pd.Timestamp:
        return pd.Timestamp(value, tz="UTC")

    train_candidates = rows.loc[rows.feature_time.between(ts(fold.train_start), ts(fold.train_end))]
    test_candidates = rows.loc[rows.feature_time.between(ts(fold.test_start), ts(fold.test_end))]
    train = train_candidates.loc[
        train_candidates.label.notna() & (train_candidates.label_end <= ts(fold.train_end))
    ].copy()
    test = test_candidates.loc[
        test_candidates.label.notna() & (test_candidates.label_end <= ts(fold.test_end))
    ].copy()
    if train.empty or test.empty:
        raise ValueError("Fold has no eligible training or test rows after purge/warm-up")
    return FoldRows(
        train, test, len(train_candidates) - len(train), len(test_candidates) - len(test)
    )


def validate_folds(folds: tuple[Fold, ...]) -> None:
    if not folds:
        raise ValueError("At least one fold is required")
    for previous, current in pairwise(folds):
        if current.test_start <= previous.test_end or current.train_end <= previous.train_end:
            raise ValueError("Fold test windows must be chronological and non-overlapping")


def development_folds() -> tuple[Fold, ...]:
    return tuple(
        Fold(date(2018, 1, 1), date(year - 1, 12, 31), date(year, 1, 1), date(year, 12, 31))
        for year in range(2021, 2025)
    )

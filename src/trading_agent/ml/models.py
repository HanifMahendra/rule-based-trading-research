"""Train-only baseline estimators with dataset evidence bound to their public API."""

from __future__ import annotations

import hashlib
import json
import warnings
from dataclasses import asdict, dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier  # type: ignore[import-untyped]
from sklearn.exceptions import ConvergenceWarning  # type: ignore[import-untyped]
from sklearn.linear_model import LogisticRegression  # type: ignore[import-untyped]
from sklearn.pipeline import Pipeline  # type: ignore[import-untyped]
from sklearn.preprocessing import StandardScaler  # type: ignore[import-untyped]
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]
from xgboost import XGBClassifier

from trading_agent.governance import DatasetEvidence, DatasetTier, DataUse, require_data_use
from trading_agent.ml.data import (
    FEATURE_COLUMNS,
    FEATURE_VERSION,
    Examples,
    Fold,
    FoldRows,
    LabelSpec,
    frame_hash,
    split_examples,
)

ModelName = Literal["logistic_regression", "random_forest", "xgboost"]


@dataclass(frozen=True)
class ModelSpec:
    name: ModelName
    seed: int = 42
    trees: int = 64
    max_depth: int = 4

    def __post_init__(self) -> None:
        if self.name not in ("logistic_regression", "random_forest", "xgboost"):
            raise ValueError("Unknown research model")
        if any(
            isinstance(v, bool) or not isinstance(v, int) or v < 1
            for v in (self.trees, self.max_depth)
        ):
            raise ValueError("Tree count and depth must be positive integers")
        if (
            isinstance(self.seed, bool)
            or not isinstance(self.seed, int)
            or not 0 <= self.seed < 2**32
        ):
            raise ValueError("Seed must be a nonnegative 32-bit integer")


@dataclass(frozen=True)
class ResearchPredictions:
    rows: pd.DataFrame
    evidence: DatasetEvidence
    model_id: str
    label_spec: LabelSpec
    validation_tier: DatasetTier = field(default=DatasetTier.RESEARCH_ONLY, init=False)
    production_validation_eligible: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        if self.evidence.validation_tier != DatasetTier.RESEARCH_ONLY:
            raise ValueError("Research predictions cannot acquire certified lineage")

    def require_use(self, use: DataUse) -> None:
        require_data_use(self.evidence, use)


@dataclass(frozen=True)
class ResearchModel:
    estimator: Any  # Library estimator boundary, deliberately not a broker-facing interface.
    evidence: DatasetEvidence
    fold: Fold
    spec: ModelSpec
    model_id: str
    training_hash: str
    training_rows: int
    scaler_mean: tuple[float, ...] | None
    label_spec: LabelSpec
    feature_version: str
    feature_columns: tuple[str, ...]
    validation_tier: DatasetTier = field(default=DatasetTier.RESEARCH_ONLY, init=False)
    production_validation_eligible: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        if self.evidence.validation_tier != DatasetTier.RESEARCH_ONLY:
            raise ValueError("Research models cannot acquire certified lineage")

    def require_use(self, use: DataUse) -> None:
        require_data_use(self.evidence, use)

    def predict(
        self, rows: pd.DataFrame, *, use: DataUse = DataUse.RESEARCH_PREDICTION
    ) -> ResearchPredictions:
        self.require_use(use)  # Runs before the estimator, including paper/RL purposes.
        if self.feature_version != FEATURE_VERSION or self.feature_columns != FEATURE_COLUMNS:
            raise ValueError("Stored model feature schema differs from this implementation")
        if rows.empty or not {"symbol", "feature_time", *FEATURE_COLUMNS}.issubset(rows.columns):
            raise ValueError("Prediction rows require identities and the fixed feature schema")
        if (
            rows[["symbol", "feature_time"]].isna().any().any()
            or rows.duplicated(["symbol", "feature_time"]).any()
            or not isinstance(rows.feature_time.dtype, pd.DatetimeTZDtype)
        ):
            raise ValueError("Prediction identities must be unique with known timezone-aware times")
        if (rows.feature_time <= pd.Timestamp(self.fold.train_end, tz="UTC")).any():
            raise ValueError("Research evaluation predictions must follow the training cutoff")
        x = rows.loc[:, list(FEATURE_COLUMNS)].to_numpy(dtype=float)
        if not np.isfinite(x).all():
            raise ValueError("Prediction features must be finite")
        with threadpool_limits(limits=1):
            probabilities = np.asarray(self.estimator.predict_proba(x), dtype=float)
        if probabilities.shape != (len(rows), 3) or not np.isfinite(probabilities).all():
            raise ValueError("Invalid class probability output")
        if (
            (probabilities < 0).any()
            or (probabilities > 1).any()
            or not np.allclose(probabilities.sum(axis=1), 1, atol=1e-6, rtol=0)
        ):
            raise ValueError("Probabilities must lie on the three-class simplex")
        output = rows.loc[:, ["symbol", "feature_time"]].copy()
        output[["p_down", "p_flat", "p_up"]] = probabilities
        output["validation_tier"] = DatasetTier.RESEARCH_ONLY.value
        output["information_phase"] = "CLOSE"
        return ResearchPredictions(output, self.evidence, self.model_id, self.label_spec)


IMPLEMENTATION_FILES = (
    "ml/models.py",
    "ml/data.py",
    "features/engine.py",
    "market_data/panel.py",
)


def implementation_hashes() -> dict[str, str]:
    """SHA256 of every source file that shapes a model's inputs, labels or estimator."""
    root = Path(__file__).resolve().parents[1]
    return {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in IMPLEMENTATION_FILES
    }


def dependency_versions() -> dict[str, str]:
    return {
        name: version(name) for name in ("numpy", "pandas", "scikit-learn", "xgboost", "joblib")
    }


def fit_research(
    examples: Examples, fold: Fold, spec: ModelSpec, *, use: DataUse = DataUse.RESEARCH_TRAINING
) -> tuple[ResearchModel, FoldRows]:
    require_data_use(examples.evidence, use)
    partition = split_examples(examples, fold)
    x = partition.train.loc[:, list(FEATURE_COLUMNS)].to_numpy(dtype=float)
    y = partition.train.label.to_numpy(dtype=int)
    if not np.isfinite(x).all() or np.unique(y).tolist() != [0, 1, 2]:
        raise ValueError("Training needs finite features and all DOWN/FLAT/UP classes")
    estimator: Any
    if spec.name == "logistic_regression":
        estimator = Pipeline(
            [
                ("scale", StandardScaler()),
                ("model", LogisticRegression(C=1.0, max_iter=2000, random_state=spec.seed)),
            ]
        )
    elif spec.name == "random_forest":
        estimator = RandomForestClassifier(
            n_estimators=spec.trees,
            max_depth=spec.max_depth,
            min_samples_leaf=5,
            n_jobs=1,
            random_state=spec.seed,
        )
    else:
        estimator = XGBClassifier(
            n_estimators=spec.trees,
            max_depth=spec.max_depth,
            learning_rate=0.05,
            objective="multi:softprob",
            num_class=3,
            eval_metric="mlogloss",
            tree_method="hist",
            n_jobs=1,
            random_state=spec.seed,
            subsample=1.0,
            colsample_bytree=1.0,
        )
    with warnings.catch_warnings(), threadpool_limits(limits=1):
        warnings.simplefilter("error", ConvergenceWarning)
        estimator.fit(x, y)  # No test rows, eval_set or early stopping.
    if np.asarray(estimator.classes_).tolist() != [0, 1, 2]:
        raise ValueError("Estimator class order differs from DOWN/FLAT/UP")
    training_hash = frame_hash(partition.train)
    identity = {
        "training_hash": training_hash,
        "dataset": asdict(examples.evidence),
        "fold": asdict(fold),
        "spec": asdict(spec),
        "labels": asdict(examples.labels),
        "feature_version": FEATURE_VERSION,
        "versions": dependency_versions(),
        "identity_version": 2,
        "implementation_sha256": implementation_hashes(),
    }
    model_id = hashlib.sha256(
        json.dumps(identity, sort_keys=True, default=str).encode()
    ).hexdigest()
    mean = (
        tuple(float(v) for v in estimator.named_steps["scale"].mean_)
        if spec.name == "logistic_regression"
        else None
    )
    return ResearchModel(
        estimator,
        examples.evidence,
        fold,
        spec,
        model_id,
        training_hash,
        len(partition.train),
        mean,
        examples.labels,
        FEATURE_VERSION,
        FEATURE_COLUMNS,
    ), partition

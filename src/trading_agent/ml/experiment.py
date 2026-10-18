"""Audited local research experiments. No ranking, promotion or broker integration."""

from __future__ import annotations

import hashlib
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import joblib  # type: ignore[import-untyped]
import numpy as np

from trading_agent.artifacts import write_json_exclusive
from trading_agent.governance import DatasetTier, DataUse, require_data_use
from trading_agent.ml.data import (
    FEATURE_COLUMNS,
    FEATURE_VERSION,
    Examples,
    Fold,
    frame_hash,
    validate_folds,
)
from trading_agent.ml.evaluation import classification_metrics
from trading_agent.ml.models import ModelSpec, dependency_versions, fit_research

DEFAULT_MODELS = (
    ModelSpec("logistic_regression"),
    ModelSpec("random_forest"),
    ModelSpec("xgboost"),
)


def source_hash() -> str:
    root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def run_experiment(
    examples: Examples,
    folds: tuple[Fold, ...],
    output: Path,
    *,
    models: tuple[ModelSpec, ...] = DEFAULT_MODELS,
    use: DataUse = DataUse.RESEARCH_TRAINING,
) -> dict[str, object]:
    require_data_use(examples.evidence, use)  # Before training OR filesystem mutation.
    validate_folds(folds)
    if not models or len({m.name for m in models}) != len(models):
        raise ValueError("Select a nonempty, unique research model suite")
    output.mkdir(parents=True, exist_ok=False)
    plan: dict[str, object] = {
        "experiment_version": 1,
        "validation_tier": DatasetTier.RESEARCH_ONLY.value,
        "production_validation_eligible": False,
        "interpretation": "RESEARCH_DIAGNOSTIC_ONLY",
        "dataset_evidence": asdict(examples.evidence),
        "feature_version": FEATURE_VERSION,
        "feature_columns": list(FEATURE_COLUMNS),
        "label_spec": asdict(examples.labels),
        "models": [asdict(m) for m in models],
        "folds": [asdict(fold) for fold in folds],
        "versions": dependency_versions(),
        "source_sha256": source_hash(),
        "input_rows": examples.input_rows,
        "invalid_feature_rows": examples.invalid_feature_rows,
        "started_at": datetime.now(UTC).isoformat(),
        "selection_performed": False,
        "promotion_performed": False,
        "pristine_holdout_claimed": False,
    }
    write_json_exclusive(plan, output / "plan.json")
    records: list[dict[str, object]] = []
    for fold_index, fold in enumerate(folds):
        for spec in models:
            name = f"fold-{fold_index:02d}-{spec.name}"
            record: dict[str, object] = {
                "name": name,
                "fold": asdict(fold),
                "model": asdict(spec),
                "validation_tier": DatasetTier.RESEARCH_ONLY.value,
                "dataset_evidence": asdict(examples.evidence),
                "production_validation_eligible": False,
            }
            try:
                model, partition = fit_research(examples, fold, spec)
                predictions = model.predict(partition.test)
                predictions.require_use(DataUse.RESEARCH_EVALUATION)
                probability_columns = ["p_down", "p_flat", "p_up"]
                p = predictions.rows[probability_columns].to_numpy(dtype=np.float64)
                y = partition.test.label.to_numpy(dtype=np.int64)
                counts = np.bincount(partition.train.label.to_numpy(dtype=int), minlength=3)
                dummy = np.tile(counts / counts.sum(), (len(y), 1))
                metrics = classification_metrics(y, p)
                # Store the bound research wrapper, not a naked estimator. This file is
                # trusted-local pickle data; no public/untrusted deserializer is provided.
                model_path = output / f"{name}.joblib"
                joblib.dump(model, model_path, compress=3)
                prediction_path = output / f"{name}-predictions.csv"
                rows = predictions.rows.copy()
                rows["label_end"] = partition.test.label_end.to_numpy()
                rows["label"] = y
                rows.to_csv(prediction_path, index=False, lineterminator="\n", mode="x")
                record.update(
                    {
                        "status": "SUCCEEDED",
                        "model_id": model.model_id,
                        "training_rows": model.training_rows,
                        "test_rows": len(y),
                        "train_class_counts": counts.tolist(),
                        "test_class_counts": np.bincount(y, minlength=3).tolist(),
                        "training_hash": model.training_hash,
                        "test_hash": frame_hash(partition.test),
                        "max_training_feature_time": str(partition.train.feature_time.max()),
                        "max_training_label_end": str(partition.train.label_end.max()),
                        "min_test_feature_time": str(partition.test.feature_time.min()),
                        "max_test_label_end": str(partition.test.label_end.max()),
                        "purged_training_rows": partition.purged_train_rows,
                        "purged_test_rows": partition.purged_test_rows,
                        "scaler_training_mean": model.scaler_mean,
                        "metrics": metrics,
                        "train_frequency_benchmark": classification_metrics(y, dummy),
                        "artifact": {
                            "path": model_path.name,
                            "sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
                            "validation_tier": DatasetTier.RESEARCH_ONLY.value,
                        },
                        "predictions": {
                            "path": prediction_path.name,
                            "sha256": hashlib.sha256(prediction_path.read_bytes()).hexdigest(),
                            "validation_tier": DatasetTier.RESEARCH_ONLY.value,
                        },
                    }
                )
            except Exception as exc:
                # Failure is explicit and persisted; the CLI exits nonzero if any fold fails.
                record.update(
                    {"status": "FAILED", "error_type": type(exc).__name__, "error": str(exc)[:1000]}
                )
            records.append(record)
            write_json_exclusive(record, output / f"{name}.json")
    report = dict(plan)
    report["status"] = "SUCCEEDED" if all(r["status"] == "SUCCEEDED" for r in records) else "FAILED"
    report["runs"] = records
    report["completed_at"] = datetime.now(UTC).isoformat()
    write_json_exclusive(report, output / "report.json")
    return report

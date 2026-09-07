import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from trading_agent.governance import RESEARCH_USES, DatasetTier, DatasetUseDenied, DataUse
from trading_agent.ml.data import FEATURE_COLUMNS, Fold, build_examples
from trading_agent.ml.evaluation import classification_metrics
from trading_agent.ml.experiment import run_experiment
from trading_agent.ml.models import ModelSpec, fit_research

FOLD = Fold(date(2020, 1, 1), date(2020, 8, 31), date(2020, 9, 1), date(2020, 12, 31))


@pytest.mark.parametrize("name", ["logistic_regression", "random_forest", "xgboost"])
def test_models_train_predict_reproduce_and_do_not_consume_labels(
    name: str, ml_bars: pd.DataFrame
) -> None:
    examples = build_examples(ml_bars)
    spec = ModelSpec(name, trees=8)  # type: ignore[arg-type]
    model, parts = fit_research(examples, FOLD, spec)
    second, _ = fit_research(examples, FOLD, spec)
    prediction = model.predict(parts.test)
    assert model.model_id == second.model_id
    np.testing.assert_allclose(
        prediction.rows[["p_down", "p_flat", "p_up"]],
        second.predict(parts.test).rows[["p_down", "p_flat", "p_up"]],
        atol=1e-12,
        rtol=0,
    )
    mutated = parts.test.copy()
    mutated["label"] = 999
    mutated["future_return"] = -999
    assert model.predict(mutated).rows.equals(prediction.rows)
    assert model.validation_tier == prediction.validation_tier == DatasetTier.RESEARCH_ONLY
    assert not model.production_validation_eligible
    for use in DataUse:
        if use not in RESEARCH_USES:
            with pytest.raises(DatasetUseDenied):
                model.predict(parts.test, use=use)
            with pytest.raises(DatasetUseDenied):
                prediction.require_use(use)


def test_scaler_is_fit_only_on_training_and_future_shift_cannot_retrain_it(
    ml_bars: pd.DataFrame,
) -> None:
    examples = build_examples(ml_bars)
    model, parts = fit_research(examples, FOLD, ModelSpec("logistic_regression"))
    np.testing.assert_allclose(
        model.scaler_mean, parts.train[list(FEATURE_COLUMNS)].mean(), atol=1e-12
    )
    changed = examples.rows.copy()
    changed.loc[
        changed.feature_time > pd.Timestamp(FOLD.train_end, tz="UTC"), list(FEATURE_COLUMNS)
    ] *= 1000
    new, _ = fit_research(replace(examples, rows=changed), FOLD, ModelSpec("logistic_regression"))
    assert model.scaler_mean == new.scaler_mean
    assert model.training_hash == new.training_hash
    np.testing.assert_array_equal(
        model.estimator.named_steps["model"].coef_, new.estimator.named_steps["model"].coef_
    )


def test_missing_class_and_nonfinite_features_fail(ml_bars: pd.DataFrame) -> None:
    examples = build_examples(ml_bars)
    rows = examples.rows.copy()
    rows.loc[rows.label.notna(), "label"] = 2
    with pytest.raises(ValueError, match="all DOWN/FLAT/UP"):
        fit_research(replace(examples, rows=rows), FOLD, ModelSpec("xgboost", trees=4))
    model, parts = fit_research(examples, FOLD, ModelSpec("logistic_regression"))
    with pytest.raises(ValueError, match="follow"):
        model.predict(parts.train)
    rows = parts.test.copy()
    rows.loc[:, FEATURE_COLUMNS[0]] = np.inf
    with pytest.raises(ValueError, match="finite"):
        model.predict(rows)


def test_metric_oracles_and_validation() -> None:
    y = np.array([0, 1, 2], dtype=np.int64)
    perfect = classification_metrics(y, np.eye(3))
    assert perfect["accuracy"] == perfect["macro_f1"] == 1
    assert perfect["log_loss"] == perfect["multiclass_brier"] == 0
    uniform = classification_metrics(y, np.full((3, 3), 1 / 3))
    assert uniform["log_loss"] == pytest.approx(np.log(3))
    assert uniform["multiclass_brier"] == pytest.approx(2 / 3)
    assert uniform["confusion_matrix"] == [[1, 0, 0], [1, 0, 0], [1, 0, 0]]
    for bad in [np.full((3, 3), 1), np.full((3, 3), np.nan), np.ones((3, 2))]:
        with pytest.raises(ValueError):
            classification_metrics(y, bad)


def test_predictions_reject_unknown_or_duplicate_information_times(ml_bars: pd.DataFrame) -> None:
    model, parts = fit_research(build_examples(ml_bars), FOLD, ModelSpec("random_forest", trees=4))
    missing = parts.test.copy()
    missing.loc[missing.index[0], "feature_time"] = pd.NaT
    naive = parts.test.copy()
    naive["feature_time"] = naive.feature_time.dt.tz_localize(None)
    duplicate = pd.concat([parts.test, parts.test.iloc[:1]])
    for bad in (missing, naive, duplicate):
        with pytest.raises(ValueError, match="identities"):
            model.predict(bad)


def test_research_objects_cannot_be_relabelled_or_change_feature_schema(
    ml_bars: pd.DataFrame,
) -> None:
    examples = build_examples(ml_bars)
    certified = replace(examples.evidence, validation_tier=DatasetTier.POINT_IN_TIME_CERTIFIED)
    with pytest.raises(ValueError):
        replace(examples, evidence=certified)
    model, parts = fit_research(examples, FOLD, ModelSpec("random_forest", trees=4))
    with pytest.raises(ValueError):
        replace(model, evidence=certified)
    with pytest.raises(ValueError):
        replace(model.predict(parts.test), evidence=certified)
    with pytest.raises(ValueError, match="feature schema"):
        replace(model, feature_columns=("future_return",)).predict(parts.test)


def test_artifact_roundtrip_preserves_denial_and_failures_are_recorded(
    ml_bars: pd.DataFrame, tmp_path: Path
) -> None:
    examples = build_examples(ml_bars)
    output = tmp_path / "good"
    report = run_experiment(
        examples, (FOLD,), output, models=(ModelSpec("random_forest", trees=4),)
    )
    assert report["status"] == "SUCCEEDED"
    saved = json.loads((output / "report.json").read_text())
    assert saved["validation_tier"] == "RESEARCH_ONLY"
    assert not saved["promotion_performed"] and not saved["selection_performed"]
    # Only deserialize the fresh trusted-local file created by this test.
    restored = joblib.load(output / "fold-00-random_forest.joblib")
    with pytest.raises(DatasetUseDenied):
        restored.require_use(DataUse.CHAMPION_PROMOTION)
    with pytest.raises(FileExistsError):
        run_experiment(examples, (FOLD,), output)
    bad = examples.rows.copy()
    bad.loc[bad.label.notna(), "label"] = 1
    failed = run_experiment(
        replace(examples, rows=bad),
        (FOLD,),
        tmp_path / "failed",
        models=(ModelSpec("random_forest", trees=4),),
    )
    assert failed["status"] == "FAILED"
    assert not list((tmp_path / "failed").glob("*.joblib"))


@pytest.mark.parametrize("use", [use for use in DataUse if use not in RESEARCH_USES])
def test_production_denied_before_training_and_artifact_creation(
    ml_bars: pd.DataFrame, tmp_path: Path, use: DataUse
) -> None:
    output = tmp_path / "denied"
    examples = build_examples(ml_bars)
    with pytest.raises(DatasetUseDenied):
        fit_research(examples, FOLD, ModelSpec("logistic_regression"), use=use)
    with pytest.raises(DatasetUseDenied):
        run_experiment(examples, (FOLD,), output, use=use)
    assert not output.exists()

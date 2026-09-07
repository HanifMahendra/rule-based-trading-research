"""Diagnostic classification metrics, explicitly not certified performance."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from sklearn.metrics import (  # type: ignore[import-untyped]
    accuracy_score,
    confusion_matrix,
    f1_score,
)


def classification_metrics(
    y: NDArray[np.int64], probabilities: NDArray[np.float64]
) -> dict[str, object]:
    p = np.asarray(probabilities, dtype=float)
    labels = np.asarray(y)
    if labels.ndim != 1 or not len(labels) or not np.isin(labels, [0, 1, 2]).all():
        raise ValueError("Targets must be a nonempty vector of DOWN/FLAT/UP classes")
    if p.shape != (len(labels), 3) or not np.isfinite(p).all() or (p < 0).any() or (p > 1).any():
        raise ValueError("Invalid probability matrix")
    if not np.allclose(p.sum(axis=1), 1, atol=1e-6, rtol=0):
        raise ValueError("Probabilities must sum to one")
    predicted = p.argmax(axis=1)
    one_hot = np.eye(3)[labels.astype(int)]
    reliability: list[dict[str, object]] = []
    for cls in range(3):
        bins: list[dict[str, object]] = []
        for i in range(10):
            mask = (p[:, cls] >= i / 10) & ((p[:, cls] < (i + 1) / 10) if i < 9 else True)
            bins.append(
                {
                    "lower": i / 10,
                    "upper": (i + 1) / 10,
                    "count": int(mask.sum()),
                    "mean_probability": float(p[mask, cls].mean()) if mask.any() else None,
                    "observed_frequency": float((labels[mask] == cls).mean())
                    if mask.any()
                    else None,
                }
            )
        reliability.append({"class": cls, "bins": bins})
    return {
        "interpretation": "RESEARCH_DIAGNOSTIC_ONLY",
        "accuracy": float(accuracy_score(labels, predicted)),
        "macro_f1": float(
            f1_score(labels, predicted, labels=[0, 1, 2], average="macro", zero_division=0)
        ),
        "log_loss": float(
            -np.log(np.clip(p[np.arange(len(labels)), labels.astype(int)], 1e-15, 1)).mean()
        ),
        "multiclass_brier": float(np.square(p - one_hot).sum(axis=1).mean()),
        "confusion_matrix": confusion_matrix(labels, predicted, labels=[0, 1, 2]).tolist(),
        "reliability": reliability,
    }

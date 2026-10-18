"""Selection-aware performance statistics: Deflated Sharpe Ratio and distribution ranks.

The Deflated Sharpe Ratio follows Bailey and López de Prado (2014), "The Deflated Sharpe
Ratio: Correcting for Selection Bias, Backtest Overfitting and Non-Normality". It uses
per-period (non-annualized) Sharpe ratios. Skewness and kurtosis are population moment
estimates, and kurtosis is non-excess (a normal distribution has 3).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import NormalDist, fmean, variance

import numpy as np
from numpy.typing import NDArray

EULER_GAMMA = 0.5772156649015329


@dataclass(frozen=True)
class DeflatedSharpe:
    sharpe: float | None  # per period
    benchmark_sharpe: float  # expected maximum Sharpe of `trials` unskilled trials (SR0)
    deflated_excess: float | None  # sharpe - benchmark_sharpe
    probability: float | None  # DSR: P(true Sharpe > SR0)
    trials: int
    observations: int
    skewness: float | None
    kurtosis: float | None


def sharpe_per_period(returns: NDArray[np.float64]) -> float | None:
    if len(returns) < 2:
        return None
    deviation = float(np.std(returns, ddof=1))
    return float(np.mean(returns)) / deviation if deviation else None


def expected_maximum_sharpe(trial_sharpes: Sequence[float]) -> float:
    """SR0: the expected maximum Sharpe among unskilled trials with the observed variance."""
    trials = len(trial_sharpes)
    if trials < 2:
        return 0.0
    normal = NormalDist()
    spread = math.sqrt(variance(trial_sharpes))
    return spread * (
        (1 - EULER_GAMMA) * normal.inv_cdf(1 - 1 / trials)
        + EULER_GAMMA * normal.inv_cdf(1 - 1 / (trials * math.e))
    )


def deflated_sharpe(
    returns: NDArray[np.float64], trial_sharpes: Sequence[float]
) -> DeflatedSharpe:
    """DSR of one return series, given the Sharpe ratios of every trial in the selection."""
    values = np.asarray(returns, dtype=np.float64)
    benchmark = expected_maximum_sharpe(trial_sharpes)
    sharpe = sharpe_per_period(values)
    count = len(values)
    if sharpe is None:
        return DeflatedSharpe(None, benchmark, None, None, len(trial_sharpes), count, None, None)
    centered = values - values.mean()
    scale = float(np.sqrt(np.mean(centered**2)))
    skewness = float(np.mean(centered**3)) / scale**3
    kurtosis = float(np.mean(centered**4)) / scale**4
    denominator = 1 - skewness * sharpe + (kurtosis - 1) / 4 * sharpe**2
    probability = (
        NormalDist().cdf((sharpe - benchmark) * math.sqrt(count - 1) / math.sqrt(denominator))
        if denominator > 0
        else None
    )
    return DeflatedSharpe(
        sharpe,
        benchmark,
        sharpe - benchmark,
        probability,
        len(trial_sharpes),
        count,
        skewness,
        kurtosis,
    )


def percentile_rank(value: float, distribution: Sequence[float]) -> float:
    """Percent of the distribution below ``value``; ties count half (midrank)."""
    if not distribution:
        raise ValueError("Empty distribution")
    below = sum(item < value for item in distribution)
    ties = sum(item == value for item in distribution)
    return 100 * (below + 0.5 * ties) / len(distribution)


def distribution_summary(values: Sequence[float]) -> dict[str, float | int]:
    if not values:
        raise ValueError("Empty distribution")
    array = np.asarray(values, dtype=np.float64)
    return {
        "count": len(values),
        "mean": fmean(values),
        "min": float(array.min()),
        "p05": float(np.percentile(array, 5)),
        "p50": float(np.percentile(array, 50)),
        "p95": float(np.percentile(array, 95)),
        "max": float(array.max()),
    }

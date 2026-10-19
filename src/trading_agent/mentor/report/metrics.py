"""Trade metrics in R after costs (spec R-P3, R-P4, R-RP1).

Only exited trades count (TP, SL, BE); positions still open at the end of the data do not.
A win is ``net R > 0``; break-even exits are their own category (they lose the cost). The 95%
interval of the expectancy is a percentile bootstrap over trades, which assumes independent
trades.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

BOOTSTRAP_SAMPLES = 10_000


def bootstrap_mean_ci(
    values: NDArray[np.float64], seed: int, samples: int = BOOTSTRAP_SAMPLES, level: float = 0.95
) -> tuple[float, float]:
    """Percentile bootstrap interval of the mean (deterministic for a seed)."""
    if len(values) == 0:
        return (float("nan"), float("nan"))
    if len(values) == 1:
        return (float(values[0]), float(values[0]))
    rng = np.random.default_rng(seed)
    means = np.empty(samples)
    for start in range(0, samples, 1000):
        stop = min(start + 1000, samples)
        picks = rng.integers(0, len(values), size=(stop - start, len(values)))
        means[start:stop] = values[picks].mean(axis=1)
    tail = (1 - level) / 2
    low, high = np.quantile(means, [tail, 1 - tail])
    return (float(low), float(high))


@dataclass(frozen=True)
class Metrics:
    trades: int
    wins: int
    losses: int
    breakevens: int
    win_rate: float
    expectancy: float
    ci_low: float
    ci_high: float
    avg_win: float
    avg_loss: float
    profit_factor: float | None
    max_drawdown: float
    breakeven_win_rate: float | None
    total_r: float


def trade_metrics(net_r: NDArray[np.float64], exit_types: Sequence[str], seed: int) -> Metrics:
    """Metrics of trades given in exit order (the drawdown follows that order)."""
    net = np.asarray(net_r, dtype=np.float64)
    n = len(net)
    kinds = np.asarray(list(exit_types), dtype=object)
    breakevens = int((kinds == "BE").sum()) if n else 0
    wins_mask = net > 0
    losses_mask = (net <= 0) & (kinds != "BE") if n else np.zeros(0, dtype=bool)
    wins = net[wins_mask]
    negatives = net[net <= 0]
    gross_win, gross_loss = float(wins.sum()), float(-negatives.sum())
    avg_win = float(wins.mean()) if len(wins) else float("nan")
    avg_loss = float(negatives.mean()) if len(negatives) else float("nan")
    if len(wins) and len(negatives) and avg_loss < 0:
        payoff = avg_win / -avg_loss
        breakeven_rate: float | None = 1.0 / (1.0 + payoff)
    else:
        breakeven_rate = None
    equity = np.cumsum(net)
    peaks = np.maximum.accumulate(np.r_[0.0, equity])[1:] if n else np.zeros(0)
    drawdown = float((peaks - equity).max()) if n else 0.0
    low, high = bootstrap_mean_ci(net, seed)
    return Metrics(
        trades=n,
        wins=int(wins_mask.sum()),
        losses=int(losses_mask.sum()),
        breakevens=breakevens,
        win_rate=float(wins_mask.mean()) if n else float("nan"),
        expectancy=float(net.mean()) if n else float("nan"),
        ci_low=low,
        ci_high=high,
        avg_win=avg_win,
        avg_loss=avg_loss,
        profit_factor=gross_win / gross_loss if gross_loss > 0 and n else None,
        max_drawdown=max(drawdown, 0.0),
        breakeven_win_rate=breakeven_rate,
        total_r=float(net.sum()),
    )

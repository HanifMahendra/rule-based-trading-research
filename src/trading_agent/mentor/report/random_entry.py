"""Random-entry baselines with identical exit rules (spec R-V5, R-RP4).

For every real order of a period, each seed places one random order of the same side and the
same geometry at a random candle of the same period: the entry sits as far from that candle's
close as the real entry sat from the real placement close, and the stop, target and
invalidation level keep their distances. It is then simulated with the same lifecycle
(cancellations, fills, break-even, exits, costs).

- ``aligned``: random candles only where the 4H bias points in the order's direction.
- ``unfiltered``: any candle; rule d (bias reversal) is switched off by giving the simulation a
  bias that always agrees, because rule d is itself a bias filter.

Random orders are simulated independently (no one-position chain).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from trading_agent.mentor.backtest.engine import Simulated
from trading_agent.mentor.detectors.htf import Bias
from trading_agent.mentor.detectors.sweep import Sweep
from trading_agent.mentor.periods import EvaluationPeriods
from trading_agent.mentor.strategy.lifecycle import simulate
from trading_agent.mentor.strategy.market import SideMarket
from trading_agent.mentor.strategy.params import SetupParams
from trading_agent.mentor.strategy.setup import Setup

EXITED = ("TP", "SL", "BE")


@dataclass(frozen=True)
class Baseline:
    name: str
    orders: int
    seeds: int
    expectancy: NDArray[np.float64]
    """Mean net R of the exited random trades, per seed (NaN without trades)."""
    r_per_order: NDArray[np.float64]
    """Sum of net R divided by the number of random orders, per seed."""
    trades: NDArray[np.int64]


def in_period_mask(
    market: SideMarket, periods: EvaluationPeriods, period: str
) -> NDArray[np.bool_]:
    times = market.c5.close_time
    if period != "in_sample":
        raise ValueError("Baselines are defined for the in-sample period only")
    mask = (times >= periods.evaluation_start) & (times < periods.holdout_start)
    for item in periods.excluded:
        mask &= ~((times >= item.start) & (times < item.end))
    out: NDArray[np.bool_] = np.asarray(mask, dtype=bool)
    out[-2:] = False  # an order needs at least one later candle
    return out


def _random_setup(real: Setup, market: SideMarket, at: int) -> Setup:
    assert real.entry is not None and real.stop is not None and real.target is not None
    assert real.placed_index is not None
    c5 = market.c5
    offset = float(c5.close[real.placed_index]) - real.entry
    entry = float(c5.close[at]) - offset
    sweep = Sweep(
        level=entry - (real.entry - real.sweep.level),
        level_index=at,
        penetration_index=at,
        closeback_index=at,
        sweep_type=real.sweep.sweep_type,
        low=entry - (real.entry - real.sweep.low),
        low_index=at,
    )
    return Setup(
        side=real.side,
        sweep=sweep,
        status="placed",
        reason="placed",
        decided_index=at,
        placed_index=at,
        entry=entry,
        stop=entry - (real.entry - real.stop),
        target=entry + (real.target - real.entry),
        rr=real.rr,
    )


def random_entry_baseline(
    simulated: Sequence[Simulated],
    periods: EvaluationPeriods,
    params: SetupParams,
    *,
    aligned: bool,
    seeds: int = 200,
    seed: int = 20261020,
) -> Baseline:
    real = [item for item in simulated if item.period == "in_sample"]
    candidates: dict[str, NDArray[np.int64]] = {}
    markets: dict[str, SideMarket] = {}
    for item in real:
        side = item.market.side
        if side in candidates:
            continue
        mask = in_period_mask(item.market, periods, "in_sample")
        if aligned:
            mask &= item.market.bias == Bias.BULLISH
            markets[side] = item.market
        else:
            always = np.full(len(item.market.bias), int(Bias.BULLISH), dtype=np.int8)
            markets[side] = replace(item.market, bias=always)
        candidates[side] = np.flatnonzero(mask).astype(np.int64)
    expectancy = np.full(seeds, np.nan)
    per_order = np.zeros(seeds)
    trades = np.zeros(seeds, dtype=np.int64)
    for number in range(seeds):
        rng = np.random.default_rng(seed + number)
        results = []
        for item in real:
            side = item.market.side
            at = int(rng.choice(candidates[side]))
            trade = simulate(markets[side], _random_setup(item.setup, markets[side], at), params)
            if trade.exit_type in EXITED and trade.net_r is not None:
                results.append(trade.net_r)
        if results:
            expectancy[number] = float(np.mean(results))
        per_order[number] = float(np.sum(results)) / len(real) if real else float("nan")
        trades[number] = len(results)
    name = "random entry, bias-aligned" if aligned else "random entry, no bias filter"
    return Baseline(name, len(real), seeds, expectancy, per_order, trades)


def percentile(value: float, distribution: NDArray[np.float64]) -> float:
    """Share (in %) of the distribution below ``value``, ties counted half; NaNs ignored."""
    finite = distribution[~np.isnan(distribution)]
    if len(finite) == 0 or np.isnan(value):
        return float("nan")
    below = float((finite < value).sum()) + 0.5 * float((finite == value).sum())
    return 100.0 * below / len(finite)

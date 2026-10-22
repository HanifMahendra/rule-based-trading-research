"""Setup construction: from a sweep to a placed limit order or a recorded rejection (spec steps
1 to 7, R-DT5, R-SM1 to R-SM6). Long logic; shorts run on the mirrored market.

Each sweep is evaluated on its own; whether the instrument is free to take the order is the
engine's concern (R-E8).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from trading_agent.mentor.detectors.htf import Bias
from trading_agent.mentor.detectors.structure import (
    find_shift,
    first_close_above,
    setup_cisd_level,
)
from trading_agent.mentor.detectors.sweep import Sweep
from trading_agent.mentor.strategy.market import SideMarket
from trading_agent.mentor.strategy.params import SetupParams


@dataclass(frozen=True)
class Setup:
    """One sweep's way to an order. Prices are in the side's frame (mirrored for shorts).

    ``status`` is ``placed`` or ``rejected`` (``reason`` says why and ``decided_index`` when).
    ``placed_index`` is the candle at whose close the order is placed; it can fill from the next.
    """

    side: str
    sweep: Sweep
    status: str
    reason: str
    decided_index: int | None
    shift_index: int | None = None
    shift_level: float | None = None
    cisd_level: float | None = None
    cisd_index: int | None = None
    context_index: int | None = None
    placed_index: int | None = None
    lowest_low: float | None = None
    entry: float | None = None
    stop: float | None = None
    target: float | None = None
    rr: float | None = None

    @property
    def same_candle_shift(self) -> bool:
        """Sweep close-back and shift on the same candle (owner default: allowed, counted)."""
        return self.shift_index is not None and self.shift_index == self.sweep.closeback_index

    @property
    def sl_extended(self) -> bool:
        """A wick went below the sweep low before the order was placed (no close below)."""
        return self.lowest_low is not None and self.lowest_low < self.sweep.low


@dataclass
class _Draft:
    side: str
    sweep: Sweep
    shift_index: int | None = None
    shift_level: float | None = None
    cisd_level: float | None = None
    cisd_index: int | None = None
    context_index: int | None = None
    lowest_low: float | None = None
    entry: float | None = None
    stop: float | None = None
    target: float | None = None
    rr: float | None = None

    def finish(self, reason: str, index: int | None, placed: bool = False) -> Setup:
        return Setup(
            side=self.side,
            sweep=self.sweep,
            status="placed" if placed else "rejected",
            reason=reason,
            decided_index=index,
            shift_index=self.shift_index,
            shift_level=self.shift_level,
            cisd_level=self.cisd_level,
            cisd_index=self.cisd_index,
            context_index=self.context_index,
            placed_index=index if placed else None,
            lowest_low=self.lowest_low,
            entry=self.entry,
            stop=self.stop,
            target=self.target,
            rr=self.rr,
        )


def nearest_target(
    market: SideMarket, index: int, entry: float, params: SetupParams
) -> float | None:
    """Nearest active BSL above the entry at the close of candle ``index`` (R-L2, R-O3, R-SM5)."""
    eps = params.eps
    if params.tp_source == "5m":
        levels = market.bsl_5m
        mask = levels.active_mask(index) & (levels.prices > entry + eps)
        return float(levels.prices[mask].min()) if mask.any() else None
    c5, c1 = market.c5, market.c1
    last_hour = int(c1.close_time.searchsorted(c5.close_time[index], side="right")) - 1
    if last_hour < 0:
        return None
    # 5M candles after the last closed 1H candle may already have traded through a 1H level.
    since = int(c5.open_time.searchsorted(c1.close_time[last_hour], side="left"))
    recent_high = float(c5.high[since : index + 1].max()) if since <= index else -np.inf
    levels = market.bsl_1h
    mask = (
        levels.active_mask(last_hour)
        & (levels.prices > entry + eps)
        & (levels.prices + eps >= recent_high)
    )
    return float(levels.prices[mask].min()) if mask.any() else None


def build_setup(market: SideMarket, sweep: Sweep, params: SetupParams) -> Setup | None:
    """The setup of one sweep, or None if the sweep type is excluded by ``sweep_variant``."""
    if params.sweep_variant == "TBS_only" and sweep.sweep_type != "TBS":
        return None
    c5, eps = market.c5, params.eps
    n = len(c5)
    draft = _Draft(market.side, sweep)
    known = sweep.closeback_index
    if market.bias[known] != Bias.BULLISH:
        return draft.finish("bias_not_aligned", known)

    shift = find_shift(
        c5, market.minor_highs, sweep, eps, params.shift_timeout, market.minor_high_confirmations
    )
    if shift.outcome != "shift" or shift.index is None:
        return draft.finish(f"shift_{shift.outcome}", shift.index)
    draft.shift_index, draft.shift_level = shift.index, shift.level

    cisd = setup_cisd_level(c5, market.directions, sweep.low_index)
    if cisd is None:
        return draft.finish("no_cisd_run", shift.index)
    draft.cisd_level = cisd.level
    cisd_index = first_close_above(
        c5, cisd.level, sweep.low_index, known + params.shift_timeout, eps
    )
    if cisd_index is None:
        return draft.finish("cisd_timeout", shift.index)
    draft.cisd_index = cisd_index
    ready = max(shift.index, cisd_index)

    if params.context_1h:
        row = int(market.hour_row[sweep.penetration_index])
        if row < 0 or not market.context[row]:
            return draft.finish("no_context", ready)
        hour_close = market.c1.close_time[row]
        context_index = int(c5.close_time.searchsorted(hour_close, side="left"))
        draft.context_index = context_index
        ready = max(ready, context_index)
        deadline = hour_close + pd.Timedelta(params.context_valid_h, unit="h")
        if ready < n and c5.close_time[ready] > deadline:
            return draft.finish("context_expired", ready)

    if ready >= n:
        return draft.finish("undecided", None)
    # While waiting for the CISD or the 1H close the sweep must stay valid (R-SM2).
    for j in range(known, ready + 1):
        if not c5.same_segment(known, j):
            return draft.finish("segment_end", j)
        if c5.close[j] < sweep.low - eps:
            return draft.finish("invalidated", j)
    if market.bias[ready] != Bias.BULLISH:
        return draft.finish("bias_changed", ready)

    draft.lowest_low = float(c5.low[sweep.penetration_index : ready + 1].min())
    anchor = draft.lowest_low if params.sl_anchor == "lowest_until_order" else sweep.low
    buffer = 0.0
    if params.buffer_atr > 0:
        if np.isnan(market.atr[ready]):
            return draft.finish("no_atr", ready)
        buffer = params.buffer_atr * float(market.atr[ready])
    draft.entry, draft.stop = cisd.level, anchor - buffer
    if draft.entry - draft.stop <= eps:
        return draft.finish("invalid_risk", ready)
    draft.target = nearest_target(market, ready, draft.entry, params)
    if draft.target is None:
        return draft.finish("no_target", ready)
    cost = params.cost
    draft.rr = (draft.target - draft.entry - cost) / (draft.entry - draft.stop + cost)
    if draft.rr < params.min_rr:
        return draft.finish("rr_below_min", ready)
    return draft.finish("placed", ready, placed=True)


def build_setups(market: SideMarket, params: SetupParams) -> tuple[Setup, ...]:
    built = (build_setup(market, sweep, params) for sweep in market.sweeps)
    return tuple(setup for setup in built if setup is not None)

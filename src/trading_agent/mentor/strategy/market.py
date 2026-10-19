"""Everything the setup state machine reads, precomputed once per side (long, or mirrored short).

All arrays are aligned with the 5M candles of that side. Values at candle ``i`` only use data
known at the close of candle ``i`` (bias, context availability) or are compared with ``i``
(liquidity trade-through indices), so the state machine stays causal.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from trading_agent.market_data.calendars import Timeframe
from trading_agent.mentor.data.resample import bucket_starts
from trading_agent.mentor.detectors.htf import Bias, atr, bias_changes, bullish_context
from trading_agent.mentor.detectors.liquidity import Levels, levels
from trading_agent.mentor.detectors.series import Candles
from trading_agent.mentor.detectors.structure import cisd_events
from trading_agent.mentor.detectors.sweep import FailedSweep, Sweep, sweeps
from trading_agent.mentor.detectors.swings import (
    Swing,
    SwingSide,
    candle_directions,
    confirmation_indices,
    intermediate_swings,
    minor_swings,
)
from trading_agent.mentor.strategy.params import SetupParams


@dataclass(frozen=True, eq=False)
class SideMarket:
    side: str
    c5: Candles
    c1: Candles
    directions: NDArray[np.int8]
    minor_highs: tuple[Swing, ...]
    minor_high_confirmations: NDArray[np.int64]
    sweeps: tuple[Sweep, ...]
    failed_sweeps: tuple[FailedSweep, ...]
    bsl_5m: Levels
    bsl_1h: Levels
    bias: NDArray[np.int8]
    """Bias visible at the close of each 5M candle (R-B2, R-T3)."""
    hour_row: NDArray[np.int64]
    """Row of the 1H candle containing each 5M candle, -1 if that 1H candle is absent."""
    context: NDArray[np.bool_]
    """Per 1H row: the R-X1 context candle (R-X2, R-DT9)."""
    opposite_cisd: NDArray[np.bool_]
    """Per 5M candle: an opposite (bearish, for longs) CISD event confirmed at its close."""
    atr: NDArray[np.float64]


def _bias_per_candle(c5: Candles, c4: Candles, eps: float) -> NDArray[np.int8]:
    changes = bias_changes(c4, eps)
    out = np.full(len(c5), int(Bias.NEUTRAL), dtype=np.int8)
    if not changes:
        return out
    effective = pd.DatetimeIndex([c4.close_time[change.index] for change in changes])
    # Candle i sees the last change whose 4H candle closed at or before close_time[i].
    positions = np.asarray(effective.searchsorted(c5.close_time, side="right")) - 1
    values = np.array([int(change.bias) for change in changes], dtype=np.int8)
    visible = positions >= 0
    out[visible] = values[positions[visible]]
    return out


def prepare_side(
    side: str, c5: Candles, c4: Candles, c1: Candles, params: SetupParams
) -> SideMarket:
    eps = params.eps
    lows = minor_swings(c5, SwingSide.LOW, eps)
    highs = minor_swings(c5, SwingSide.HIGH, eps)
    found, failed = sweeps(c5, levels(c5, intermediate_swings(c5, lows, eps), eps), eps, params.k)
    hours = bucket_starts(c5.open_time, Timeframe.H1, params.grid)
    hour_row = c1.open_time.get_indexer(hours).astype(np.int64)
    opposite = c5.mirror()
    opposite_events = cisd_events(opposite, candle_directions(opposite, eps, params.doji_rule), eps)
    opposite_cisd = np.zeros(len(c5), dtype=bool)
    opposite_cisd[[event.index for event in opposite_events]] = True
    highs_1h = minor_swings(c1, SwingSide.HIGH, eps)
    return SideMarket(
        side=side,
        c5=c5,
        c1=c1,
        directions=candle_directions(c5, eps, params.doji_rule),
        minor_highs=highs,
        minor_high_confirmations=confirmation_indices(highs),
        sweeps=found,
        failed_sweeps=failed,
        bsl_5m=levels(c5, intermediate_swings(c5, highs, eps), eps),
        bsl_1h=levels(c1, intermediate_swings(c1, highs_1h, eps), eps),
        bias=_bias_per_candle(c5, c4, eps),
        hour_row=hour_row,
        context=bullish_context(c1, eps),
        opposite_cisd=opposite_cisd,
        atr=atr(c5, params.atr_period),
    )


def prepare_market(
    c5: Candles, c4: Candles, c1: Candles, params: SetupParams
) -> tuple[SideMarket, SideMarket]:
    """Long market and short (mirrored) market."""
    return (
        prepare_side("long", c5, c4, c1, params),
        prepare_side("short", c5.mirror(), c4.mirror(), c1.mirror(), params),
    )

"""4H bias (R-B1, R-B2), 1H context (R-X1, R-X2) and ATR (R-O6).

Bias and context only change on complete (usable) candles. A data hole resets the bias to
neutral and forgets the swing levels (R-DT6): what happened during the hole is unknown.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

import numpy as np
import pandas as pd

from trading_agent.mentor.detectors.series import BoolArray, Candles, FloatArray
from trading_agent.mentor.detectors.swings import SwingSide, minor_swings


class Bias(IntEnum):
    BEARISH = -1
    NEUTRAL = 0
    BULLISH = 1


@dataclass(frozen=True)
class BiasChange:
    """The bias became ``bias`` at the close of 4H candle ``index`` (``level`` = broken swing,
    or NaN for a reset at a data hole)."""

    index: int
    bias: Bias
    level: float


def bias_changes(candles: Candles, eps: float) -> tuple[BiasChange, ...]:
    highs = minor_swings(candles, SwingSide.HIGH, eps)
    lows = minor_swings(candles, SwingSide.LOW, eps)
    changes: list[BiasChange] = []
    state = Bias.NEUTRAL
    last_high: float | None = None
    last_low: float | None = None
    next_high = next_low = 0
    for t in range(len(candles)):
        if t > 0 and not candles.same_segment(t - 1, t):
            last_high = last_low = None
            if state is not Bias.NEUTRAL:
                state = Bias.NEUTRAL
                changes.append(BiasChange(t, state, float("nan")))
        while next_high < len(highs) and highs[next_high].confirmed_index <= t:
            last_high = highs[next_high].price
            next_high += 1
        while next_low < len(lows) and lows[next_low].confirmed_index <= t:
            last_low = lows[next_low].price
            next_low += 1
        if not candles.usable[t]:
            continue
        high_level = last_high if last_high is not None else np.inf
        low_level = last_low if last_low is not None else -np.inf
        up = bool(candles.close[t] > high_level + eps)
        down = bool(candles.close[t] < low_level - eps)
        if up and not down and state is not Bias.BULLISH:
            state = Bias.BULLISH
            changes.append(BiasChange(t, state, float(high_level)))
        elif down and not up and state is not Bias.BEARISH:
            state = Bias.BEARISH
            changes.append(BiasChange(t, state, float(low_level)))
    return tuple(changes)


def bias_at(candles: Candles, changes: tuple[BiasChange, ...], instant: pd.Timestamp) -> Bias:
    """The bias visible at ``instant``: after the last change whose 4H candle has closed."""
    closes = candles.close_time
    state = Bias.NEUTRAL
    for change in changes:
        if closes[change.index] <= instant:
            state = change.bias
        else:
            break
    return state


def bullish_context(candles: Candles, eps: float) -> BoolArray:
    """1H candle ``i`` swept the previous candle's low and closed back above it (R-X1).

    Both candles must be complete and in one segment.
    """
    context = np.zeros(len(candles), dtype=bool)
    if len(candles) < 2:
        return context
    previous_low = candles.low[:-1]
    swept = candles.low[1:] < previous_low - eps
    back = candles.close[1:] > previous_low + eps
    usable = candles.usable[1:] & candles.usable[:-1]
    joined = candles.segment[1:] == candles.segment[:-1]
    context[1:] = swept & back & usable & joined
    return context


def atr(candles: Candles, period: int = 14) -> FloatArray:
    """Wilder's ATR (RMA of true range), as TradingView's default ``ta.atr`` (R-DT7).

    NaN until ``period`` true ranges exist. The first true range is ``high - low``.
    """
    n = len(candles)
    out = np.full(n, np.nan)
    if n == 0:
        return out
    previous_close = np.r_[np.nan, candles.close[:-1]]
    true_range = np.fmax(
        candles.high - candles.low,
        np.fmax(np.abs(candles.high - previous_close), np.abs(candles.low - previous_close)),
    )
    if n < period:
        return out
    value = float(true_range[:period].mean())
    out[period - 1] = value
    for i in range(period, n):
        value = (value * (period - 1) + true_range[i]) / period
        out[i] = value
    return out

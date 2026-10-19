"""Shift (R-H1, R-H2) and CISD (R-I1, R-I2) on 5M candles, long logic.

Bearish CISD events (cancellation rule c) are the bullish events of the mirrored candles.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from trading_agent.mentor.detectors.series import Candles
from trading_agent.mentor.detectors.sweep import Sweep
from trading_agent.mentor.detectors.swings import (
    BEARISH,
    Swing,
    confirmation_indices,
    last_confirmed,
)

ShiftOutcome = Literal["shift", "invalidated", "timeout", "segment_end", "undecided"]


@dataclass(frozen=True)
class ShiftResult:
    """``index`` is the shift candle (``outcome == 'shift'``) or the candle that ended the
    search; ``level`` is the minor swing high that was closed above."""

    outcome: ShiftOutcome
    index: int | None
    level: float | None = None
    level_index: int | None = None


def find_shift(
    candles: Candles,
    minor_highs: Sequence[Swing],
    sweep: Sweep,
    eps: float,
    timeout: int,
    confirmed_by: NDArray[np.int64] | None = None,
) -> ShiftResult:
    """First candle from the close-back on that closes above the last confirmed minor swing
    high (R-H2). A close below ``sweep.low`` first ends the setup; so does a data hole.

    The search covers the close-back candle and the next ``timeout`` candles (R-DT5).
    ``confirmed_by`` (the swings' confirmation indices) can be passed to avoid recomputing it.
    """
    if confirmed_by is None:
        confirmed_by = confirmation_indices(minor_highs)
    start = sweep.closeback_index
    stop = start + timeout
    for j in range(start, min(stop, len(candles) - 1) + 1):
        if not candles.same_segment(start, j):
            return ShiftResult("segment_end", j)
        if candles.close[j] < sweep.low - eps:
            return ShiftResult("invalidated", j)
        swing = last_confirmed(minor_highs, confirmed_by, j)
        if swing is not None and candles.close[j] > swing.price + eps:
            return ShiftResult("shift", j, swing.price, swing.index)
    if stop <= len(candles) - 1:
        return ShiftResult("timeout", stop)
    return ShiftResult("undecided", None)


@dataclass(frozen=True)
class CisdLevel:
    """Open of the first candle of the bearish run ``run_start..run_end`` (R-I2)."""

    level: float
    run_start: int
    run_end: int


def setup_cisd_level(
    candles: Candles, directions: NDArray[np.int8], sweep_low_index: int
) -> CisdLevel | None:
    """The last bearish run ending at or before the candle that set the sweep low.

    Runs are broken by any non-bearish candle (a doji included) and by data holes.
    """
    end = sweep_low_index
    while end >= 0 and directions[end] != BEARISH:
        end -= 1
        if end >= 0 and not candles.same_segment(end, sweep_low_index):
            return None
    if end < 0:
        return None
    start = end
    while (
        start - 1 >= 0
        and directions[start - 1] == BEARISH
        and candles.same_segment(start - 1, end)
    ):
        start -= 1
    return CisdLevel(float(candles.open[start]), start, end)


def first_close_above(
    candles: Candles, level: float, start: int, stop: int, eps: float
) -> int | None:
    """First candle in ``start..stop`` (inclusive, one segment) closing above ``level``."""
    for j in range(start, min(stop, len(candles) - 1) + 1):
        if not candles.same_segment(start, j):
            return None
        if candles.close[j] > level + eps:
            return j
    return None


@dataclass(frozen=True)
class CisdEvent:
    """A candle (``index``) closed above the open of the last completed bearish run."""

    index: int
    level: float
    run_start: int
    run_end: int


def cisd_events(
    candles: Candles, directions: NDArray[np.int8], eps: float
) -> tuple[CisdEvent, ...]:
    """Every bullish CISD: for each completed bearish run, the first later close above the open
    of its first candle, before another bearish run completes. Each run fires at most once."""
    found: list[CisdEvent] = []
    latest: tuple[int, int] | None = None  # last completed run (start, end)
    fired = False
    current: int | None = None  # start of an ongoing run
    for t in range(len(candles)):
        if t > 0 and not candles.same_segment(t - 1, t):
            latest, fired, current = None, False, None
        if directions[t] == BEARISH:
            if current is None:
                current = t
        elif current is not None:
            latest, fired, current = (current, t - 1), False, None
        if latest is not None and not fired and candles.close[t] > candles.open[latest[0]] + eps:
            found.append(CisdEvent(t, float(candles.open[latest[0]]), latest[0], latest[1]))
            fired = True
    return tuple(found)

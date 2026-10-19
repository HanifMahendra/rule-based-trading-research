"""Liquidity levels and their sweptness (spec R-L1, R-L2, R-DT3).

A level is a swing price. It is **active** at candle ``t`` when it is confirmed
(``confirmed_index <= t``), not yet traded through, and not expired. An unexpected data hole
expires it, because what happened during the hole is unknown, unless the hole's known price
bounds (R-D1f) show that the missing bars certainly did not trade through it.

``first_through`` returns, per level, the first later candle that trades through it (a low below
an SSL, a high above a BSL). The array is computed once from the whole series, but it is only
ever compared with ``t`` ("not traded through up to t"), which is knowable at ``t``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from trading_agent.mentor.detectors.series import Candles, FloatArray, IntArray
from trading_agent.mentor.detectors.swings import Swing, SwingSide


def _first_below(values: FloatArray, starts: IntArray, thresholds: FloatArray) -> IntArray:
    """For each query, the first index ``j >= start`` with ``values[j] < threshold`` (else n).

    Sparse table of range minima plus binary lifting, vectorized over queries.
    """
    n = len(values)
    position = starts.astype(np.int64).copy()
    if n == 0 or len(starts) == 0:
        return np.full(len(starts), n, dtype=np.int64)
    table = [values]
    width = 1
    while width * 2 <= n:
        previous = table[-1]
        table.append(np.minimum(previous[:-width], previous[width:]))
        width *= 2
    for level in range(len(table) - 1, -1, -1):
        span = 1 << level
        block = table[level]
        can_jump = position + span <= n
        safe = np.where(can_jump, position, 0)
        jump = can_jump & (block[np.minimum(safe, len(block) - 1)] >= thresholds)
        position = np.where(jump, position + span, position)
    return np.minimum(position, n)


def segment_ends(candles: Candles) -> IntArray:
    """For each candle, the index of the first candle of the next segment (n if none)."""
    n = len(candles)
    ends = np.full(n, n, dtype=np.int64)
    starts = np.flatnonzero(np.diff(candles.segment) != 0) + 1
    for begin, end in zip(np.r_[0, starts], np.r_[starts, n], strict=True):
        ends[begin:end] = end
    return ends


@dataclass(frozen=True)
class Levels:
    """Swing levels of one side with their through and expiry indices (aligned arrays)."""

    swings: tuple[Swing, ...]
    through: IntArray
    expiry: IntArray
    prices: FloatArray
    confirmed: IntArray

    def active_mask(self, at: int) -> NDArray[np.bool_]:
        """All levels usable at candle ``at`` (vectorized :meth:`active`)."""
        return (self.confirmed <= at) & (at < np.minimum(self.through, self.expiry))

    def active(self, position: int, at: int) -> bool:
        """Whether level ``position`` is usable at candle ``at`` (confirmed, untouched, alive)."""
        swing = self.swings[position]
        return bool(
            swing.confirmed_index <= at < min(self.through[position], self.expiry[position])
        )


def levels(candles: Candles, swings: Sequence[Swing], eps: float) -> Levels:
    """Through and expiry indices for swing levels of one side."""
    n = len(candles)
    if not swings:
        empty = np.zeros(0, dtype=np.int64)
        return Levels((), empty, empty, np.zeros(0), empty)
    starts = np.fromiter((s.index + 1 for s in swings), dtype=np.int64, count=len(swings))
    prices = np.fromiter((s.price for s in swings), dtype=np.float64, count=len(swings))
    if swings[0].side is SwingSide.LOW:
        through = _first_below(candles.low, starts, prices - eps)
    else:
        through = _first_below(-candles.high, starts, -(prices + eps))
    ends = segment_ends(candles)
    expiry = ends[np.minimum(starts - 1, n - 1)]
    # A level survives a hole only if the hole's known price bounds certainly did not reach it.
    low_side = swings[0].side is SwingSide.LOW
    while True:
        row = np.minimum(expiry, n - 1)
        bound = candles.hole_low[row] if low_side else candles.hole_high[row]
        safe = bound >= prices - eps if low_side else bound <= prices + eps
        advance = (expiry < n) & ~np.isnan(bound) & safe
        if not advance.any():
            break
        expiry = np.where(advance, ends[row], expiry)
    confirmed = np.fromiter((s.confirmed_index for s in swings), dtype=np.int64, count=len(swings))
    return Levels(tuple(swings), np.minimum(through, n), expiry, prices, confirmed)

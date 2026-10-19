"""Candle direction (R-C1, R-C2) and minor/intermediate swings (R-S1 to R-S4)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from trading_agent.mentor.detectors.series import Candles

DojiRule = Literal["abs_body", "body_10pct"]
BULLISH, DOJI, BEARISH = 1, 0, -1


def candle_directions(
    candles: Candles, eps: float, doji_rule: DojiRule = "abs_body"
) -> NDArray[np.int8]:
    """+1 bullish (close - open > eps), -1 bearish (open - close > eps), 0 doji.

    ``body_10pct`` (variant) also counts a candle as doji when its body is at most 10% of its
    range.
    """
    body = candles.close - candles.open
    directions = np.where(body > eps, BULLISH, np.where(-body > eps, BEARISH, DOJI)).astype(np.int8)
    if doji_rule == "body_10pct":
        span = candles.high - candles.low
        directions[np.abs(body) <= 0.1 * span + eps] = DOJI
    elif doji_rule != "abs_body":
        raise ValueError(f"Unknown doji rule {doji_rule!r}")
    return directions


class SwingSide(StrEnum):
    HIGH = "high"
    LOW = "low"


@dataclass(frozen=True)
class Swing:
    """A swing at candle ``index``; knowable at the close of candle ``confirmed_index``."""

    side: SwingSide
    index: int
    price: float
    confirmed_index: int
    intermediate: bool = False


def minor_swings(candles: Candles, side: SwingSide, eps: float) -> tuple[Swing, ...]:
    """Three-candle pivots, strict on both sides (R-S1, R-S2).

    All three candles must be usable and in one segment; the swing is confirmed when the
    right-hand candle closes.
    """
    n = len(candles)
    if n < 3:
        return ()
    values = candles.high if side is SwingSide.HIGH else -candles.low
    middle = values[1:-1]
    pivot = (middle > values[:-2] + eps) & (middle > values[2:] + eps)
    usable = candles.usable[:-2] & candles.usable[1:-1] & candles.usable[2:]
    joined = candles.segment[:-2] == candles.segment[2:]
    indices = np.flatnonzero(pivot & usable & joined) + 1
    prices = candles.high if side is SwingSide.HIGH else candles.low
    return tuple(Swing(side, int(i), float(prices[i]), int(i) + 1) for i in indices)


def intermediate_swings(
    candles: Candles, minors: Sequence[Swing], eps: float
) -> tuple[Swing, ...]:
    """Minor swings beyond both neighbouring minor swings of the same side (R-S3).

    Confirmed with the next minor swing (R-S4). The three swings must lie in one segment.
    """
    found = []
    for previous, current, following in zip(minors, minors[1:], minors[2:], strict=False):
        if not candles.same_segment(previous.index, following.index):
            continue
        if current.side is SwingSide.HIGH:
            beyond = current.price > previous.price + eps and current.price > following.price + eps
        else:
            beyond = current.price < previous.price - eps and current.price < following.price - eps
        if beyond:
            found.append(
                Swing(current.side, current.index, current.price, following.confirmed_index, True)
            )
    return tuple(found)


def last_confirmed(
    swings: Sequence[Swing], confirmed_by: NDArray[np.int64], at: int
) -> Swing | None:
    """The most recently confirmed swing with ``confirmed_index <= at``.

    ``confirmed_by`` is the sorted array of the swings' confirmation indices.
    """
    position = int(np.searchsorted(confirmed_by, at, side="right")) - 1
    return swings[position] if position >= 0 else None


def confirmation_indices(swings: Sequence[Swing]) -> NDArray[np.int64]:
    indices = np.fromiter((s.confirmed_index for s in swings), dtype=np.int64, count=len(swings))
    if (np.diff(indices) < 0).any():
        raise ValueError("Swings must be ordered by confirmation")
    return indices

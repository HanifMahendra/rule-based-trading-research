"""Sell-side liquidity sweeps on 5M candles: TBS and TS (spec R-W1 to R-W5, R-DT4).

Long logic only; short sweeps are found on mirrored candles. At candle ``t`` the candidates are
the SSL levels (unswept intermediate swing lows) that ``t`` trades through first. When ``t``
takes several at once, the sweep refers to the highest one, the nearest below price (R-DT4).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from trading_agent.mentor.detectors.liquidity import Levels
from trading_agent.mentor.detectors.series import Candles

SweepType = Literal["TBS", "TS"]


@dataclass(frozen=True)
class Sweep:
    """``level`` was traded through at ``penetration_index`` and closed back above at
    ``closeback_index`` (the sweep is knowable at that candle's close). ``low`` is the lowest
    low from penetration to close-back, set by candle ``low_index`` (the earliest on ties).
    """

    level: float
    level_index: int
    penetration_index: int
    closeback_index: int
    sweep_type: SweepType
    low: float
    low_index: int


@dataclass(frozen=True)
class FailedSweep:
    """A level traded through without a close back above within ``k`` candles."""

    level: float
    level_index: int
    penetration_index: int


def sweeps(
    candles: Candles, ssl: Levels, eps: float, k: int = 1
) -> tuple[tuple[Sweep, ...], tuple[FailedSweep, ...]]:
    if k < 0:
        raise ValueError("k must be non-negative")
    candidates: dict[int, list[int]] = defaultdict(list)
    for position, swing in enumerate(ssl.swings):
        t = int(ssl.through[position])
        # Taken by candle t only if the level was confirmed before t and still alive at t.
        if t < len(candles) and swing.confirmed_index <= t - 1 and t < ssl.expiry[position]:
            candidates[t].append(position)

    found: list[Sweep] = []
    failed: list[FailedSweep] = []
    for t in sorted(candidates):
        position = max(candidates[t], key=lambda p: ssl.swings[p].price)
        level = ssl.swings[position].price
        anchor = ssl.swings[position].index
        closeback = None
        decided = t + k <= len(candles) - 1  # otherwise the outcome is not knowable yet
        if candles.close[t] > level + eps:
            closeback = t
        else:
            for j in range(t + 1, min(t + k, len(candles) - 1) + 1):
                if not candles.same_segment(t, j):
                    decided = True
                    break
                if candles.close[j] > level + eps:
                    closeback = j
                    break
        if closeback is None:
            if decided:
                failed.append(FailedSweep(level, anchor, t))
            continue
        window = candles.low[t : closeback + 1]
        offset = int(window.argmin())
        found.append(
            Sweep(
                level=level,
                level_index=anchor,
                penetration_index=t,
                closeback_index=closeback,
                sweep_type="TBS" if closeback == t else "TS",
                low=float(window[offset]),
                low_index=t + offset,
            )
        )
    return tuple(found), tuple(failed)

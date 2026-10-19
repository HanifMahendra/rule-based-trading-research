"""Walk-forward selection (spec R-V3, R-V3a, R-V7, R-RP3).

On each training window the combination with the highest expectancy (mean net R) among those
with at least ``min_trades`` exited trades is chosen; ties go to the earlier combination in the
predeclared grid order. Its trades placed in the following test window are the out-of-sample
result. A window without a qualifying combination contributes nothing (and is reported).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import pandas as pd

WindowSpan = tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]  # train start, test start, test end


@dataclass(frozen=True)
class WindowChoice:
    train_start: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    chosen: str | None
    train_trades: int
    train_expectancy: float | None
    test_trades: int


@dataclass(frozen=True)
class WalkForwardResult:
    windows: tuple[WindowChoice, ...]
    test_trades: pd.DataFrame


def _between(trades: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    times = trades["order_time"]
    selected: pd.DataFrame = trades[(times >= start) & (times < end)]
    return selected


def select_and_evaluate(
    trades: Mapping[str, pd.DataFrame],
    order: Sequence[str],
    windows: Sequence[WindowSpan],
    min_trades: int,
) -> WalkForwardResult:
    """``trades[combo]`` holds exited trades with ``order_time`` (UTC) and ``net_r``."""
    choices: list[WindowChoice] = []
    tested: list[pd.DataFrame] = []
    for train_start, test_start, test_end in windows:
        best: tuple[float, str, int] | None = None
        for combo in order:
            train = _between(trades[combo], train_start, test_start)
            if len(train) < min_trades:
                continue
            expectancy = float(train["net_r"].mean())
            if best is None or expectancy > best[0]:
                best = (expectancy, combo, len(train))
        if best is None:
            choices.append(WindowChoice(train_start, test_start, test_end, None, 0, None, 0))
            continue
        test = _between(trades[best[1]], test_start, test_end)
        tested.append(test.assign(window_start=test_start))
        choices.append(
            WindowChoice(train_start, test_start, test_end, best[1], best[2], best[0], len(test))
        )
    columns = [*next(iter(trades.values())).columns, "window_start"] if trades else []
    combined = pd.concat(tested, ignore_index=True) if tested else pd.DataFrame(columns=columns)
    return WalkForwardResult(tuple(choices), combined)

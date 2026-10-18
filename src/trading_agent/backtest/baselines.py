"""Versioned deterministic baselines; all sizing uses the observed close only."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal, localcontext
from typing import Literal

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from trading_agent.backtest.accounting import CONTEXT, ZERO, Side, Snapshot, number
from trading_agent.backtest.engine import Intent

BaselineName = Literal["buy_hold", "momentum", "mean_reversion", "trend"]


@dataclass(frozen=True)
class Baseline:
    name: BaselineName
    lookback: int = 20
    long_window: int = 50
    allocation: Decimal = Decimal("0.90")
    reversion_threshold: Decimal = Decimal("0.05")

    def __post_init__(self) -> None:
        if self.name not in ("buy_hold", "momentum", "mean_reversion", "trend"):
            raise ValueError("Unknown baseline")
        if any(
            isinstance(n, bool) or not isinstance(n, int) or n < 2
            for n in (self.lookback, self.long_window)
        ):
            raise ValueError("Windows must be integers >= 2")
        if self.long_window <= self.lookback:
            raise ValueError("Long window must exceed lookback")
        number(self.allocation, positive=True)
        number(self.reversion_threshold, positive=True)
        if self.allocation > 1 or self.reversion_threshold >= 1:
            raise ValueError("Invalid allocation or reversion threshold")

    @property
    def version(self) -> str:
        return (
            f"{self.name}-v1:l{self.lookback}:long{self.long_window}:"
            f"a{self.allocation}:threshold{self.reversion_threshold}"
        )

    def __call__(self, history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
        if self.name == "buy_hold" and history.timestamp.nunique() != 1:
            return []
        positions = {p.symbol: p.quantity for p in portfolio.positions}
        series = closes_by_symbol(history)
        intents: list[Intent] = []
        with localcontext(CONTEXT):
            sleeve = portfolio.equity * self.allocation / len(series)
            for symbol, close in series.items():
                held = positions.get(symbol, ZERO)
                active = signal_active(
                    self.name,
                    close,
                    held,
                    lookback=self.lookback,
                    long_window=self.long_window,
                    reversion_threshold=self.reversion_threshold,
                )
                target = target_quantity(sleeve, close) if active else ZERO
                delta = target - held
                if delta:
                    intents.append(Intent(symbol, Side.BUY if delta > 0 else Side.SELL, abs(delta)))
        return intents


def closes_by_symbol(history: pd.DataFrame) -> dict[str, NDArray[np.float64]]:
    """Each symbol's closes in history row order, keyed in sorted symbol order.

    Factorizing once replaces a string comparison over the whole history per symbol.
    """
    codes, uniques = pd.factorize(history["symbol"])
    values = history["close"].to_numpy(dtype=np.float64)
    order = {str(symbol): code for code, symbol in enumerate(uniques)}
    return {symbol: values[codes == order[symbol]] for symbol in sorted(order)}


def signal_active(
    name: BaselineName,
    close: NDArray[np.float64],
    held: Decimal,
    *,
    lookback: int,
    long_window: int,
    reversion_threshold: Decimal,
) -> bool:
    """The v1 signal rules, shared verbatim by later baseline versions."""
    current = Decimal(str(close[-1]))
    if name == "buy_hold":
        return True
    if name == "momentum":
        return len(close) > lookback and current > Decimal(str(close[-lookback - 1]))
    if name == "trend":
        return bool(
            len(close) >= long_window and close[-lookback:].mean() > close[-long_window:].mean()
        )
    if len(close) < lookback:
        return False
    average = Decimal(str(close[-lookback:].mean()))
    return current < average if held else current < average * (1 - reversion_threshold)


def target_quantity(sleeve: Decimal, close: NDArray[np.float64]) -> Decimal:
    """Close-time units for a sleeve, truncated to eight fractional digits."""
    with localcontext(CONTEXT):
        return (sleeve / Decimal(str(close[-1]))).quantize(
            Decimal("0.00000001"), rounding=ROUND_DOWN
        )


def baseline_suite() -> tuple[Baseline, ...]:
    names: tuple[BaselineName, ...] = ("buy_hold", "momentum", "mean_reversion", "trend")
    return tuple(Baseline(name) for name in names)

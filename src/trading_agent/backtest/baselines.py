"""Versioned deterministic baselines; all sizing uses the observed close only."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal, localcontext
from typing import Literal

import pandas as pd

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
        symbols = sorted(history.symbol.unique())
        intents: list[Intent] = []
        with localcontext(CONTEXT):
            sleeve = portfolio.equity * self.allocation / len(symbols)
            for symbol in symbols:
                close = history.loc[history.symbol == symbol, "close"]
                current = Decimal(str(close.iloc[-1]))
                held = positions.get(symbol, ZERO)
                if self.name == "buy_hold":
                    active = True
                elif self.name == "momentum":
                    active = len(close) > self.lookback and current > Decimal(
                        str(close.iloc[-self.lookback - 1])
                    )
                elif self.name == "trend":
                    active = (
                        len(close) >= self.long_window
                        and close.iloc[-self.lookback :].mean()
                        > close.iloc[-self.long_window :].mean()
                    )
                else:
                    if len(close) < self.lookback:
                        active = False
                    else:
                        average = Decimal(str(close.iloc[-self.lookback :].mean()))
                        active = (
                            current < average
                            if held
                            else current < average * (1 - self.reversion_threshold)
                        )
                target = (
                    (sleeve / current).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
                    if active
                    else ZERO
                )
                delta = target - held
                if delta:
                    intents.append(Intent(symbol, Side.BUY if delta > 0 else Side.SELL, abs(delta)))
        return intents


def baseline_suite() -> tuple[Baseline, ...]:
    names: tuple[BaselineName, ...] = ("buy_hold", "momentum", "mean_reversion", "trend")
    return tuple(Baseline(name) for name in names)

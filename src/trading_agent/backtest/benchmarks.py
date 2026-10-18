"""Baseline suite v2: benchmarks, banded rebalancing and the random-entry null model.

All strategies are asset-agnostic: they read only each symbol's close history and size
with close-time quantities, exactly like the v1 baselines. v1 classes stay unchanged; any new
behavior carries a new version string.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from typing import Literal

import numpy as np
import pandas as pd

from trading_agent.backtest.accounting import CONTEXT, ZERO, Side, Snapshot, number
from trading_agent.backtest.baselines import closes_by_symbol, signal_active, target_quantity
from trading_agent.backtest.engine import Intent

SignalName = Literal["momentum", "mean_reversion", "trend"]
DEFAULT_BAND = Decimal("0.10")
DEFAULT_ALLOCATION = Decimal("0.90")


def banded_delta(target: Decimal, held: Decimal, band: Decimal) -> Decimal:
    """Units to trade. Entries and exits always trade; resizing only beyond the band.

    The deviation is relative to the target: ``|target - held| / target > band``. A zero band
    reproduces v1 daily rebalancing.
    """
    if target == held:
        return ZERO
    if target == 0 or held == 0 or band == 0:
        return target - held
    with localcontext(CONTEXT):
        return target - held if abs(target - held) / target > band else ZERO


def _intent(symbol: str, delta: Decimal) -> Intent:
    return Intent(symbol, Side.BUY if delta > 0 else Side.SELL, abs(delta))


def _validate_sizing(allocation: Decimal, band: Decimal) -> None:
    number(allocation, positive=True)
    number(band)
    if allocation > 1 or band >= 1:
        raise ValueError("Allocation must be in (0, 1] and the band in [0, 1)")


@dataclass(frozen=True)
class SignalBaselineV2:
    """v1 signal rules with a rebalance tolerance band instead of daily resizing."""

    name: SignalName
    lookback: int = 20
    long_window: int = 50
    allocation: Decimal = DEFAULT_ALLOCATION
    reversion_threshold: Decimal = Decimal("0.05")
    rebalance_band: Decimal = DEFAULT_BAND

    def __post_init__(self) -> None:
        if self.name not in ("momentum", "mean_reversion", "trend"):
            raise ValueError("Unknown signal baseline")
        if not 2 <= self.lookback < self.long_window:
            raise ValueError("Windows must satisfy 2 <= lookback < long_window")
        _validate_sizing(self.allocation, self.rebalance_band)
        number(self.reversion_threshold, positive=True)

    @property
    def version(self) -> str:
        return (
            f"{self.name}-v2:l{self.lookback}:long{self.long_window}:a{self.allocation}:"
            f"threshold{self.reversion_threshold}:band{self.rebalance_band}"
        )

    @property
    def warmup_sessions(self) -> int:
        """Sessions before the signal can first be active."""
        if self.name == "momentum":
            return self.lookback
        if self.name == "trend":
            return self.long_window - 1
        return self.lookback - 1

    def __call__(self, history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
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
                delta = banded_delta(target, held, self.rebalance_band)
                if delta:
                    intents.append(_intent(symbol, delta))
        return intents


@dataclass(frozen=True)
class SingleAssetHold:
    """Buy one asset at the first observed close and hold it (for example SPY)."""

    symbol: str
    allocation: Decimal = DEFAULT_ALLOCATION

    def __post_init__(self) -> None:
        if not self.symbol:
            raise ValueError("Symbol required")
        _validate_sizing(self.allocation, ZERO)

    @property
    def version(self) -> str:
        return f"{self.symbol.lower()}_hold-v1:a{self.allocation}"

    def __call__(self, history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
        if history.timestamp.nunique() != 1:
            return []
        series = closes_by_symbol(history)
        if self.symbol not in series:
            raise ValueError(f"{self.symbol} is not in the panel")
        with localcontext(CONTEXT):
            target = target_quantity(portfolio.equity * self.allocation, series[self.symbol])
        return [_intent(self.symbol, target)] if target else []


@dataclass(frozen=True)
class EqualWeight:
    """Equal-weight benchmark across the panel, rebalanced only beyond the band."""

    allocation: Decimal = DEFAULT_ALLOCATION
    rebalance_band: Decimal = DEFAULT_BAND

    def __post_init__(self) -> None:
        _validate_sizing(self.allocation, self.rebalance_band)

    @property
    def version(self) -> str:
        return f"equal_weight-v1:a{self.allocation}:band{self.rebalance_band}"

    def __call__(self, history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
        positions = {p.symbol: p.quantity for p in portfolio.positions}
        series = closes_by_symbol(history)
        intents: list[Intent] = []
        with localcontext(CONTEXT):
            sleeve = portfolio.equity * self.allocation / len(series)
            for symbol, close in series.items():
                held = positions.get(symbol, ZERO)
                delta = banded_delta(target_quantity(sleeve, close), held, self.rebalance_band)
                if delta:
                    intents.append(_intent(symbol, delta))
        return intents


def _symbol_stream(symbol: str) -> int:
    return int.from_bytes(hashlib.sha256(symbol.encode("utf-8")).digest()[:8], "big")


@dataclass
class RandomEntry:
    """Random-entry null model: per-symbol two-state Markov chain with matched behavior.

    After ``warmup_sessions``, a flat symbol enters with probability
    ``exposure / ((1 - exposure) * mean_holding_sessions)`` and an active one exits with
    probability ``1 / mean_holding_sessions`` (see ``exit_probability`` for the capped case).
    The stationary share of time in the market is therefore ``exposure``. Each symbol draws
    from its own seeded PCG64 stream (seed, SHA256 of the symbol), so results do not depend
    on universe order or on parallelism. Instances keep state: use one instance per backtest run.
    """

    seed: int
    exposure: float
    mean_holding_sessions: float
    warmup_sessions: int = 0
    allocation: Decimal = DEFAULT_ALLOCATION
    rebalance_band: Decimal = ZERO
    _active: dict[str, bool] = field(default_factory=dict, init=False, repr=False, compare=False)
    _streams: dict[str, np.random.Generator] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _sessions: int = field(default=0, init=False, repr=False, compare=False)
    _last: pd.Timestamp | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if isinstance(self.seed, bool) or not 0 <= self.seed < 2**32:
            raise ValueError("Seed must be a nonnegative 32-bit integer")
        if not 0 <= self.exposure <= 1 or not self.mean_holding_sessions >= 1:
            raise ValueError("Exposure must be in [0, 1] and mean holding >= 1 session")
        if self.warmup_sessions < 0:
            raise ValueError("Warm-up must be nonnegative")
        _validate_sizing(self.allocation, self.rebalance_band)

    @property
    def entry_probability(self) -> float:
        if self.exposure >= 1:
            return 1.0
        return min(1.0, self.exposure / ((1 - self.exposure) * self.mean_holding_sessions))

    @property
    def exit_probability(self) -> float:
        """1 / mean holding, unless entry is capped at 1; then exposure takes priority.

        The stationary share in the market is entry / (entry + exit). With entry capped at 1,
        exit = (1 - exposure) / exposure keeps that share equal to ``exposure`` at the cost of
        a longer mean holding period.
        """
        if self.exposure >= 1:
            return 0.0
        uncapped = self.exposure / ((1 - self.exposure) * self.mean_holding_sessions)
        if uncapped > 1:
            return (1 - self.exposure) / self.exposure
        return 1 / self.mean_holding_sessions

    @property
    def version(self) -> str:
        return (
            f"random_entry-v1:seed{self.seed}:exposure{self.exposure:.6f}:"
            f"hold{self.mean_holding_sessions:.6f}:warmup{self.warmup_sessions}:"
            f"a{self.allocation}:band{self.rebalance_band}"
        )

    def __call__(self, history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
        latest = pd.Timestamp(history.timestamp.max())
        if self._last is not None and latest <= self._last:
            raise ValueError("RandomEntry is stateful: use a new instance for each run")
        self._last = latest
        session = self._sessions
        self._sessions += 1
        positions = {p.symbol: p.quantity for p in portfolio.positions}
        series = closes_by_symbol(history)
        intents: list[Intent] = []
        with localcontext(CONTEXT):
            sleeve = portfolio.equity * self.allocation / len(series)
            for symbol, close in series.items():
                active = False
                if session >= self.warmup_sessions:
                    stream = self._streams.setdefault(
                        symbol, np.random.default_rng([self.seed, _symbol_stream(symbol)])
                    )
                    draw = float(stream.random())
                    if self._active.get(symbol, False):
                        active = draw >= self.exit_probability
                    else:
                        active = draw < self.entry_probability
                self._active[symbol] = active
                held = positions.get(symbol, ZERO)
                target = target_quantity(sleeve, close) if active else ZERO
                delta = banded_delta(target, held, self.rebalance_band)
                if delta:
                    intents.append(_intent(symbol, delta))
        return intents

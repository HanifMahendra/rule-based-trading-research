"""Epsilon price comparisons and order-fill rules (spec R-E2a, R-E9, R-E10, R-E11).

Prices are float64, so trading logic never compares them for exact equality. The epsilon only
absorbs representation noise; how far price must trade through a limit is a separate,
explicit parameter in price units (``fill_through``, owner variants 0 and 0.01). Limit rules
apply to entries and to take-profit exits; stop-losses are stop orders that trigger on touch,
with optional adverse slippage in ticks.
"""

from __future__ import annotations

from typing import Literal

from trading_agent.mentor.instruments import InstrumentSpec

Side = Literal["buy", "sell"]


def price_at_or_below(price: float, level: float, epsilon: float) -> bool:
    return price <= level + epsilon


def price_at_or_above(price: float, level: float, epsilon: float) -> bool:
    return price >= level - epsilon


def price_below(price: float, level: float, epsilon: float) -> bool:
    return price < level - epsilon


def price_above(price: float, level: float, epsilon: float) -> bool:
    return price > level + epsilon


def _through(fill_through: float) -> float:
    if not fill_through >= 0:
        raise ValueError("fill_through must be non-negative")
    return fill_through


def buy_limit_filled(
    *, low: float, limit: float, spec: InstrumentSpec, fill_through: float = 0.0
) -> bool:
    """A buy limit fills when the candle's low reaches ``limit - fill_through``."""
    return price_at_or_below(low, limit - _through(fill_through), spec.price_epsilon)


def sell_limit_filled(
    *, high: float, limit: float, spec: InstrumentSpec, fill_through: float = 0.0
) -> bool:
    """A sell limit fills when the candle's high reaches ``limit + fill_through``."""
    return price_at_or_above(high, limit + _through(fill_through), spec.price_epsilon)


def sell_stop_triggered(*, low: float, stop: float, spec: InstrumentSpec) -> bool:
    """A sell stop (a long position's SL) triggers when the candle's low touches it."""
    return price_at_or_below(low, stop, spec.price_epsilon)


def buy_stop_triggered(*, high: float, stop: float, spec: InstrumentSpec) -> bool:
    """A buy stop (a short position's SL) triggers when the candle's high touches it."""
    return price_at_or_above(high, stop, spec.price_epsilon)


def stop_fill_price(
    *, stop: float, side: Side, spec: InstrumentSpec, slippage_ticks: int = 0
) -> float:
    """Stop fill price with ``slippage_ticks`` of adverse slippage (default 0)."""
    if slippage_ticks < 0:
        raise ValueError("slippage_ticks must be non-negative")
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    slippage = slippage_ticks * spec.tick_size
    return stop + slippage if side == "buy" else stop - slippage

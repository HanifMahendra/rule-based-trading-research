"""Epsilon price comparisons and limit-fill rules (spec R-E2, R-E9, R-E10).

Prices are float64, so trading logic never compares them for exact equality. The epsilon only
absorbs representation noise; how far price must trade through a limit is a separate,
explicit parameter (``fill_through_ticks``).
"""

from __future__ import annotations

from trading_agent.mentor.instruments import InstrumentSpec


def price_at_or_below(price: float, level: float, epsilon: float) -> bool:
    return price <= level + epsilon


def price_at_or_above(price: float, level: float, epsilon: float) -> bool:
    return price >= level - epsilon


def price_below(price: float, level: float, epsilon: float) -> bool:
    return price < level - epsilon


def price_above(price: float, level: float, epsilon: float) -> bool:
    return price > level + epsilon


def _through(fill_through_ticks: int, spec: InstrumentSpec) -> float:
    if fill_through_ticks < 0:
        raise ValueError("fill_through_ticks must be non-negative")
    return fill_through_ticks * spec.tick_size


def buy_limit_filled(
    *, low: float, limit: float, spec: InstrumentSpec, fill_through_ticks: int = 0
) -> bool:
    """A buy limit fills when the candle's low reaches ``limit - fill_through_ticks * tick``."""
    trigger = limit - _through(fill_through_ticks, spec)
    return price_at_or_below(low, trigger, spec.price_epsilon)


def sell_limit_filled(
    *, high: float, limit: float, spec: InstrumentSpec, fill_through_ticks: int = 0
) -> bool:
    """A sell limit fills when the candle's high reaches ``limit + fill_through_ticks * tick``."""
    trigger = limit + _through(fill_through_ticks, spec)
    return price_at_or_above(high, trigger, spec.price_epsilon)

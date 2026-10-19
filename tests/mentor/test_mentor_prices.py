from __future__ import annotations

import math

import pytest

from trading_agent.mentor.instruments import DEFAULT_PRICE_EPSILON, InstrumentSpec
from trading_agent.mentor.prices import (
    buy_limit_filled,
    price_above,
    price_at_or_above,
    price_at_or_below,
    price_below,
    sell_limit_filled,
)

SPEC = InstrumentSpec(symbol="TEST", tick_size=0.01)  # test value, not a real tick


def test_default_epsilon_is_owner_value() -> None:
    assert DEFAULT_PRICE_EPSILON == 1e-6
    assert SPEC.price_epsilon == 1e-6


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"symbol": "", "tick_size": 0.01}, "symbol"),
        ({"symbol": "XAUUSD", "tick_size": 0.0}, "tick_size"),
        ({"symbol": "XAUUSD", "tick_size": math.inf}, "tick_size"),
        ({"symbol": "XAUUSD", "tick_size": 0.01, "price_epsilon": 0.0}, "price_epsilon"),
        ({"symbol": "XAUUSD", "tick_size": 0.01, "price_epsilon": 0.005}, "price_epsilon"),
    ],
)
def test_invalid_instrument_specs_fail(kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        InstrumentSpec(**kwargs)  # type: ignore[arg-type]


def test_comparisons_tolerate_float_noise_but_not_a_tick() -> None:
    level = 2000.1
    noisy = 2000.0 + 0.1  # 2000.1 plus binary rounding noise
    eps = SPEC.price_epsilon
    assert price_at_or_below(noisy, level, eps) and price_at_or_above(noisy, level, eps)
    assert not price_below(noisy, level, eps) and not price_above(noisy, level, eps)
    one_tick_lower = level - SPEC.tick_size
    assert price_below(one_tick_lower, level, eps)
    assert price_above(level, one_tick_lower, eps)
    assert not price_at_or_below(level, one_tick_lower, eps)
    assert not price_at_or_above(one_tick_lower, level, eps)


def test_buy_limit_touch_fills_by_default() -> None:
    assert buy_limit_filled(low=2000.0, limit=2000.0, spec=SPEC)
    assert buy_limit_filled(low=2000.0 + 1e-9, limit=2000.0, spec=SPEC)
    assert not buy_limit_filled(low=2000.01, limit=2000.0, spec=SPEC)


def test_fill_through_one_tick_needs_price_beyond_the_limit() -> None:
    assert not buy_limit_filled(low=2000.0, limit=2000.0, spec=SPEC, fill_through_ticks=1)
    assert buy_limit_filled(low=1999.99, limit=2000.0, spec=SPEC, fill_through_ticks=1)
    assert not sell_limit_filled(high=2000.0, limit=2000.0, spec=SPEC, fill_through_ticks=1)
    assert sell_limit_filled(high=2000.01, limit=2000.0, spec=SPEC, fill_through_ticks=1)
    assert sell_limit_filled(high=2000.0, limit=2000.0, spec=SPEC)
    assert not sell_limit_filled(high=1999.99, limit=2000.0, spec=SPEC)


def test_negative_fill_through_fails() -> None:
    with pytest.raises(ValueError, match="fill_through_ticks"):
        buy_limit_filled(low=1.0, limit=1.0, spec=SPEC, fill_through_ticks=-1)

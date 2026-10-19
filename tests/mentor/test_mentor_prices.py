from __future__ import annotations

import math

import pytest

from trading_agent.mentor.instruments import DEFAULT_PRICE_EPSILON, InstrumentSpec
from trading_agent.mentor.prices import (
    buy_limit_filled,
    buy_stop_triggered,
    price_above,
    price_at_or_above,
    price_at_or_below,
    price_below,
    sell_limit_filled,
    sell_stop_triggered,
    stop_fill_price,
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


def test_take_profit_limits_use_the_same_fill_through_rule() -> None:
    # A long position's TP is a sell limit; a short position's TP is a buy limit (SQ-26).
    assert sell_limit_filled(high=2010.0, limit=2010.0, spec=SPEC)
    assert not sell_limit_filled(high=2010.0, limit=2010.0, spec=SPEC, fill_through_ticks=1)
    assert sell_limit_filled(high=2010.01, limit=2010.0, spec=SPEC, fill_through_ticks=1)
    assert not buy_limit_filled(low=1990.0, limit=1990.0, spec=SPEC, fill_through_ticks=1)


def test_stops_trigger_on_touch_without_trading_through() -> None:
    # A long position's SL is a sell stop; a short position's SL is a buy stop.
    assert sell_stop_triggered(low=1990.0, stop=1990.0, spec=SPEC)
    assert sell_stop_triggered(low=1990.0 + 1e-9, stop=1990.0, spec=SPEC)
    assert not sell_stop_triggered(low=1990.01, stop=1990.0, spec=SPEC)
    assert buy_stop_triggered(high=2010.0, stop=2010.0, spec=SPEC)
    assert not buy_stop_triggered(high=2009.99, stop=2010.0, spec=SPEC)


def test_stop_fill_price_applies_adverse_slippage_in_ticks() -> None:
    assert stop_fill_price(stop=1990.0, side="sell", spec=SPEC) == 1990.0
    assert stop_fill_price(stop=1990.0, side="sell", spec=SPEC, slippage_ticks=2) == pytest.approx(
        1989.98
    )
    assert stop_fill_price(stop=2010.0, side="buy", spec=SPEC, slippage_ticks=2) == pytest.approx(
        2010.02
    )
    with pytest.raises(ValueError, match="slippage_ticks"):
        stop_fill_price(stop=1990.0, side="sell", spec=SPEC, slippage_ticks=-1)
    with pytest.raises(ValueError, match="side"):
        stop_fill_price(stop=1990.0, side="hold", spec=SPEC)  # type: ignore[arg-type]


def test_xauusd_histdata_tick_size() -> None:
    from trading_agent.mentor.instruments import XAUUSD_HISTDATA

    assert XAUUSD_HISTDATA.tick_size == 0.001
    assert XAUUSD_HISTDATA.price_epsilon < XAUUSD_HISTDATA.tick_size / 2

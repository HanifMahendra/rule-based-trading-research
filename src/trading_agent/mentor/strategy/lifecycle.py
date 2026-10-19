"""Order and position lifecycle of one placed setup (spec steps 8 and 9, section 6, R-SM7 to
R-SM10). Long logic in the side's frame; R multiples are invariant to the mirror.

Order phase, per candle after placement: intrabar fill and TP-touch first (R-K2: on the same
candle TP is assumed first), then the close-based cancellations b, c, d, then the timeout e.
Position phase: gap opens beyond SL or TP (R-E7), then SL before TP on the same candle (R-E3),
then the break-even trigger at the close, effective from the next candle (R-M3).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from trading_agent.mentor.detectors.htf import Bias
from trading_agent.mentor.detectors.swings import confirmation_indices, last_confirmed
from trading_agent.mentor.prices import (
    buy_limit_filled,
    price_at_or_above,
    price_at_or_below,
    sell_limit_filled,
    sell_stop_triggered,
    stop_fill_price,
)
from trading_agent.mentor.strategy.market import SideMarket
from trading_agent.mentor.strategy.params import SetupParams
from trading_agent.mentor.strategy.setup import Setup


@dataclass(frozen=True)
class Trade:
    """Result of one placed setup.

    ``outcome``: ``filled``, ``cancelled`` or ``pending_at_end``. ``end_index`` is the last
    candle during which the order or position occupied the instrument (R-E8).
    ``exit_type``: ``TP``, ``SL``, ``BE`` or ``open_at_end``; ``exit_note`` marks exits at a gap
    open (``gap_open``) or after a data hole (``data_hole``).
    """

    setup: Setup
    outcome: str
    reason: str
    end_index: int
    fill_index: int | None = None
    breakeven_index: int | None = None
    exit_index: int | None = None
    exit_price: float | None = None
    exit_type: str | None = None
    exit_note: str | None = None
    gross_r: float | None = None
    cost_r: float | None = None
    net_r: float | None = None


def _closed(
    setup: Setup,
    params: SetupParams,
    fill: int,
    exit_index: int,
    price: float,
    kind: str,
    note: str | None,
    breakeven: int | None,
) -> Trade:
    assert setup.entry is not None and setup.stop is not None
    risk = setup.entry - setup.stop
    gross = (price - setup.entry) / risk
    cost = params.cost / risk
    return Trade(
        setup, "filled", kind, exit_index, fill, breakeven, exit_index, price, kind, note,
        gross, cost, gross - cost,
    )


def simulate(market: SideMarket, setup: Setup, params: SetupParams) -> Trade:
    if setup.status != "placed" or setup.placed_index is None:
        raise ValueError("Only placed setups can be simulated")
    assert setup.entry is not None and setup.stop is not None and setup.target is not None
    c5, spec, eps = market.c5, params.instrument, params.eps
    placed, entry, target = setup.placed_index, setup.entry, setup.target
    n = len(c5)
    for j in range(placed + 1, n):
        if not c5.same_segment(j - 1, j):
            return Trade(setup, "cancelled", "data_hole", j - 1)
        filled = buy_limit_filled(
            low=float(c5.low[j]), limit=entry, spec=spec, fill_through=params.fill_through_price
        )
        if params.cancel_a and price_at_or_above(float(c5.high[j]), target, eps):
            return Trade(setup, "cancelled", "a_tp_touched", j)
        if filled:
            return _position(market, setup, params, j)
        if c5.close[j] < setup.sweep.low - eps:
            return Trade(setup, "cancelled", "b_close_below_sweep_low", j)
        if params.cancel_c == "any" and market.opposite_cisd[j]:
            return Trade(setup, "cancelled", "c_opposite_cisd", j)
        if market.bias[j] == Bias.BEARISH:
            return Trade(setup, "cancelled", "d_bias_reversed", j)
        if j - placed >= params.timeout_n:
            return Trade(setup, "cancelled", "e_timeout", j)
    return Trade(setup, "pending_at_end", "pending_at_end", n - 1)


def _position(market: SideMarket, setup: Setup, params: SetupParams, fill: int) -> Trade:
    assert setup.entry is not None and setup.stop is not None and setup.target is not None
    c5, spec, eps = market.c5, params.instrument, params.eps
    entry, target, risk = setup.entry, setup.target, setup.entry - setup.stop
    stop = setup.stop
    breakeven: int | None = None
    confirmed_by = confirmation_indices(market.minor_highs)

    def stop_price(level: float) -> float:
        slip = params.sl_slippage_ticks
        return stop_fill_price(stop=level, side="sell", spec=spec, slippage_ticks=slip)

    def exit_at(j: int, price: float, kind: str | None = None, note: str | None = None) -> Trade:
        kind = kind or ("BE" if breakeven is not None else "SL")
        return _closed(setup, params, fill, j, price, kind, note, breakeven)

    # The fill candle: the stop can be hit after the fill; the target cannot (R-SM8).
    if sell_stop_triggered(low=float(c5.low[fill]), stop=stop, spec=spec):
        return exit_at(fill, stop_price(stop), "SL")
    for j in range(fill, len(c5)):
        if j > fill:
            opened = float(c5.open[j])
            if not c5.same_segment(j - 1, j):
                bound = float(c5.hole_low[j])
                if np.isnan(bound) or bound <= stop + eps:
                    return exit_at(j, min(stop_price(stop), opened), note="data_hole")
            if price_at_or_below(opened, stop, eps):
                return exit_at(j, min(opened, stop_price(stop)), note="gap_open")
            if price_at_or_above(opened, target + params.fill_through_price, eps):
                return exit_at(j, target, "TP", "gap_open")
            if sell_stop_triggered(low=float(c5.low[j]), stop=stop, spec=spec):
                return exit_at(j, stop_price(stop))
            high = float(c5.high[j])
            if sell_limit_filled(
                high=high, limit=target, spec=spec, fill_through=params.fill_through_price
            ):
                return exit_at(j, target, "TP")
        if breakeven is None and _breakeven_due(market, params, fill, j, entry, risk, confirmed_by):
            breakeven = j
            stop = max(stop, entry)
    last = len(c5) - 1
    return Trade(setup, "filled", "open_at_end", last, fill, breakeven, None, None, "open_at_end")


def _breakeven_due(
    market: SideMarket,
    params: SetupParams,
    fill: int,
    j: int,
    entry: float,
    risk: float,
    confirmed_by: np.typing.NDArray[np.int64],
) -> bool:
    """R-M1/R-M3: decided at the close of candle ``j``, effective from ``j + 1``."""
    c5, eps = market.c5, params.eps
    if params.breakeven == "plus_1r":
        # The fill candle's high may predate the fill, so it does not count (R-SM9).
        return j > fill and bool(c5.high[j] >= entry + risk - eps)
    swing = last_confirmed(market.minor_highs, confirmed_by, j)
    return (
        swing is not None
        and swing.confirmed_index >= fill
        and bool(c5.close[j] > swing.price + eps)
    )

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal, getcontext, localcontext
from random import Random

import pytest

from trading_agent.backtest.accounting import (
    CONTEXT,
    Costs,
    Event,
    Fill,
    Ledger,
    Order,
    Phase,
    RejectedFill,
    Side,
)

D = Decimal
DAY = date(2024, 1, 2)
FREE = Costs(D(0), D(0), D(0))


def trade(
    ident: str,
    side: Side,
    qty: str,
    price: str,
    *,
    fee: str = "0",
    symbol: str = "AAPL",
    offset: int = 1,
) -> Fill:
    order = Order(ident, symbol, side, D(qty), DAY)
    return Fill(
        ident + ":fill", order, DAY + timedelta(days=offset), D(qty), D(price), D(price), D(fee)
    )


def test_hand_calculated_partial_and_full_exit() -> None:
    initial = Ledger.start(D(1000))
    bought = initial.apply(trade("buy", Side.BUY, "10", "10", fee="2"))
    assert initial.cash == 1000  # immutable source state
    assert bought.cash == 898
    assert bought.positions[0].average_cost == D("10.2")
    _, mark = bought.mark(Event(DAY + timedelta(days=1), Phase.OPEN), {"AAPL": D(12)})
    assert (mark.equity, mark.realized, mark.unrealized) == (1018, 0, 18)
    partial = bought.apply(trade("sell1", Side.SELL, "4", "12", fee="1"))
    assert partial.cash == 945
    assert partial.positions[0].basis == D("61.2")
    assert partial.realized == D("6.2")
    final = partial.apply(trade("sell2", Side.SELL, "6", "9", fee="1"))
    assert final.positions == ()
    assert final.cash == 998
    assert final.realized == -2
    assert final.fees == 4
    assert final.notional == 202
    assert [d.pnl for d in final.disposals] == [D("6.2"), D("-8.2")]


def test_partial_fill_replay_conflicts_and_overfill() -> None:
    order = Order("one", "AAPL", Side.BUY, D(3), DAY)
    f1 = Fill("a", order, DAY + timedelta(days=1), D(1), D(10), D(10), D(1))
    f2 = replace(f1, id="b", quantity=D(2), price=D(12), reference=D(12), fee=D(2))
    state = Ledger.start(D(100)).apply(f1).apply(f2)
    assert state.cash == 63
    assert state.positions[0].basis == 37
    assert state.apply(f1) is state
    with pytest.raises(ValueError, match="Conflicting fill"):
        state.apply(replace(f1, fee=D(2)))
    with pytest.raises(ValueError, match="Conflicting order"):
        state.apply(replace(f1, id="c", order=replace(order, quantity=D(4))))
    with pytest.raises(ValueError, match="Cumulative"):
        state.apply(replace(f1, id="c"))


def test_rejections_are_atomic() -> None:
    state = Ledger.start(D(100))
    for fill in [
        trade("cash", Side.BUY, "10", "10", fee="1"),
        trade("short", Side.SELL, "1", "10"),
    ]:
        with pytest.raises(RejectedFill):
            state.apply(fill)
        assert state == Ledger.start(D(100))
    owned = state.apply(trade("buy", Side.BUY, "1", "1"))
    with pytest.raises(RejectedFill, match="sell fees"):
        owned.apply(trade("sell", Side.SELL, "1", "1", fee="101"))


def test_fee_and_slippage_not_double_counted_flat_round_trip() -> None:
    costs = Costs(D(100), D(100), D(1))
    buy = costs.fill(Order("b", "AAPL", Side.BUY, D(10), DAY), DAY + timedelta(days=1), D(10))
    sell = costs.fill(Order("s", "AAPL", Side.SELL, D(10), DAY), DAY + timedelta(days=1), D(10))
    state = Ledger.start(D(1000)).apply(buy).apply(sell)
    assert buy.price == D("10.1") and sell.price == D("9.9")
    assert state.slippage == 2
    assert state.fees == 4  # fixed 2 + 1% of gross 200
    assert state.cash == 994
    assert state.realized == -(state.fees + state.slippage)


def test_event_order_missing_marks_and_drawdown() -> None:
    state = Ledger.start(D(100)).apply(trade("b", Side.BUY, "10", "10"))
    event = Event(DAY + timedelta(days=1), Phase.CLOSE)
    with pytest.raises(ValueError, match="Missing fresh"):
        state.mark(event, {})
    state, mark = state.mark(event, {"AAPL": D(8)})
    assert mark.drawdown == D("0.2")  # baseline includes initial capital
    assert mark.equity == 80
    with pytest.raises(ValueError, match="Out-of-order"):
        state.apply(trade("old", Side.SELL, "1", "10"))
    with pytest.raises(ValueError, match="Out-of-order"):
        state.mark(Event(DAY, Phase.OPEN), {"AAPL": D(10)})
    state, high = state.mark(Event(DAY + timedelta(days=2), Phase.CLOSE), {"AAPL": D(12)})
    state, low = state.mark(Event(DAY + timedelta(days=3), Phase.CLOSE), {"AAPL": D(9)})
    assert high.drawdown == 0 and low.drawdown == D("0.25")
    assert state.cash == 0 and state.positions[0].basis == 100


@pytest.mark.parametrize("bad", [D("NaN"), D("Infinity"), D("-1"), D(0)])
def test_invalid_capital_or_prices_fail(bad: Decimal) -> None:
    with pytest.raises(ValueError):
        Ledger.start(bad)
    with pytest.raises(ValueError):
        trade("bad", Side.BUY, "1", str(bad))


def test_bad_timing_side_slippage_and_corrupt_state() -> None:
    with pytest.raises(ValueError, match="strictly after"):
        trade("same", Side.BUY, "1", "10", offset=0)
    with pytest.raises(ValueError):
        Order("x", "AAPL", "BUY", D(1), DAY)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Costs(slippage_bps=D(10000))
    with pytest.raises(ValueError, match="adverse"):
        replace(trade("x", Side.BUY, "1", "10"), price=D(9))
    with pytest.raises(ValueError, match="identity"):
        replace(Ledger.start(D(100)), cash=D(101)).apply(trade("x", Side.BUY, "1", "10"))


def test_seeded_multi_asset_transitions_and_exact_replay() -> None:
    rng = Random(42)
    state = Ledger.start(D(100000))
    accepted: list[Fill] = []
    with localcontext(CONTEXT):
        for index in range(250):
            symbol = rng.choice(["AAPL", "MSFT", "SPY"])
            existing = next((p.quantity for p in state.positions if p.symbol == symbol), D(0))
            side = Side.SELL if existing and rng.random() < 0.5 else Side.BUY
            quantity = (
                min(existing, D(rng.randint(1, 7))) if side == Side.SELL else D(rng.randint(1, 7))
            )
            fill = trade(
                str(index),
                side,
                str(quantity),
                str(rng.randint(10, 100)),
                fee="0.13",
                symbol=symbol,
                offset=index + 1,
            )
            state = state.apply(fill)
            accepted.append(fill)
            assert state.apply(fill) is state
            prices = {p.symbol: D(rng.randint(10, 100)) for p in state.positions}
            state, snapshot = state.mark(Event(fill.session, Phase.CLOSE), prices)
            assert abs(
                snapshot.equity - state.initial_cash - snapshot.realized - snapshot.unrealized
            ) < D("1e-22")
        replay = Ledger.start(D(100000))
        for fill in accepted:
            replay = replay.apply(fill)
        assert (replay.cash, replay.positions, replay.realized, replay.fees) == (
            state.cash,
            state.positions,
            state.realized,
            state.fees,
        )


def test_decimal_results_ignore_callers_precision_and_full_exit_dust() -> None:
    initial_precision = getcontext().prec
    try:
        getcontext().prec = 6
        state = Ledger.start(D(100)).apply(trade("b", Side.BUY, "3", "10", fee="1"))
        state = state.apply(trade("s1", Side.SELL, "1", "10"))
        state = state.apply(trade("s2", Side.SELL, "2", "10"))
        assert state.positions == () and state.cash == 99
        assert abs(state.realized + 1) < D("1e-25")
    finally:
        getcontext().prec = initial_precision

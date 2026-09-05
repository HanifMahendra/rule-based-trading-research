from dataclasses import replace
from decimal import Decimal

import pandas as pd
import pytest

from trading_agent.backtest.accounting import Costs, Phase, Side, Snapshot
from trading_agent.backtest.engine import Intent, run_backtest
from trading_agent.backtest.metrics import evaluate

D = Decimal
FREE = Costs(D(0), D(0), D(0))


def bars() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": ["AAPL"] * 4,
            "timestamp": pd.date_range("2024-01-02", periods=4, tz="UTC"),
            "open": [10, 12, 9, 11],
            "high": [11, 14, 12, 13],
            "low": [9, 11, 8, 10],
            "close": [10, 13, 10, 12],
            "volume": [1000] * 4,
            "source": "test",
            "adjustment_status": "adjusted",
        }
    )


def scheduled(history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
    count = history["timestamp"].nunique()
    if count == 1:
        return [Intent("AAPL", Side.BUY, D(5))]
    if count in (2, 4):
        return [Intent("AAPL", Side.SELL, D(5))]
    return []


def test_next_open_timing_final_expiry_and_golden_metrics() -> None:
    result = run_backtest(
        bars(), scheduled, price_mode="synthetic_adjusted", initial_cash=D(100), costs=FREE
    )
    assert [(f.price, f.order.side) for f in result.ledger.fills] == [
        (12, Side.BUY),
        (9, Side.SELL),
    ]
    assert [s.equity for s in result.snapshots if s.event.phase == Phase.CLOSE] == [
        100,
        105,
        85,
        85,
    ]
    assert result.orders[-1].status == "EXPIRED"
    assert result.ledger.cash == 85
    metrics = evaluate(result)
    assert metrics.cumulative_return == pytest.approx(-0.15)
    assert metrics.maximum_drawdown == pytest.approx(20 / 105)
    assert metrics.gross_traded_notional == 105
    assert metrics.turnover_equity_denominator == 95
    assert metrics.gross_two_way_turnover == pytest.approx(105 / 95)
    assert metrics.win_rate == 0 and metrics.profit_factor == 0
    assert metrics.disposal_count == 1 and metrics.daily_periods == 4
    assert result.production_validation_eligible is False


def test_gap_affordability_rejects_no_clipping() -> None:
    result = run_backtest(bars(), scheduled, price_mode="synthetic_adjusted", initial_cash=D(50))
    assert result.ledger.cash == 50 and not result.ledger.fills
    assert result.orders[0].status == "REJECTED"
    assert result.orders[0].order.quantity == 5


def test_open_fills_ignore_same_day_future_fields() -> None:
    original = bars()
    mutated = original.copy()
    mutated.loc[1, ["high", "close", "low", "volume"]] = [10000, 9999, 1, 0]
    first = run_backtest(original, scheduled, price_mode="synthetic_adjusted")
    second = run_backtest(mutated, scheduled, price_mode="synthetic_adjusted")
    assert first.ledger.fills[0] == second.ledger.fills[0]
    assert first.snapshots[2] == second.snapshots[2]


def test_prefix_future_mutation_input_order_and_callback_isolation() -> None:
    def causal(history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
        assert "future_label" not in history
        assert history.timestamp.max().date() == portfolio.event.session
        answer = scheduled(history, portfolio)
        history.loc[:, "close"] = 999  # cannot mutate the engine's bars
        return answer

    original = bars()
    original["future_label"] = [99] * 4
    mutated = original.copy()
    mutated.loc[3, ["open", "high", "low", "close"]] *= 10
    first = run_backtest(original, causal, price_mode="synthetic_adjusted")
    second = run_backtest(mutated, causal, price_mode="synthetic_adjusted")
    assert first.snapshots[:6] == second.snapshots[:6]
    assert first.ledger.fills == second.ledger.fills
    shuffled = run_backtest(
        original.sample(frac=1, random_state=2), causal, price_mode="synthetic_adjusted"
    )
    assert first == shuffled


@pytest.mark.parametrize(
    "failure",
    ["raw", "unverified", "duplicate", "naive", "midday", "nan", "infinity", "ohlc", "missing"],
)
def test_unsafe_data_fails(failure: str) -> None:
    frame = bars()
    if failure in ("raw", "unverified"):
        frame.loc[0, "adjustment_status"] = failure
    elif failure == "duplicate":
        frame = pd.concat([frame, frame.iloc[:1]])
    elif failure == "naive":
        frame["timestamp"] = frame["timestamp"].dt.tz_localize(None)
    elif failure == "midday":
        frame["timestamp"] = pd.date_range("2024-01-02 12:00", periods=4, tz="UTC")
    elif failure == "nan":
        frame.loc[0, "close"] = None
    elif failure == "infinity":
        frame["close"] = float("inf")
    elif failure == "ohlc":
        frame.loc[0, "high"] = 1
    elif failure == "missing":
        second = frame.iloc[1:].copy()
        second["symbol"] = "MSFT"
        frame = pd.concat([frame, second])
    with pytest.raises(ValueError):
        run_backtest(frame, scheduled, price_mode="synthetic_adjusted")


def test_explicit_mode_and_unknown_asset_rejection() -> None:
    with pytest.raises(ValueError, match="Explicit"):
        run_backtest(bars(), scheduled, price_mode="raw")
    with pytest.raises(ValueError, match="outside"):
        run_backtest(
            bars(), lambda h, p: [Intent("MSFT", Side.BUY, D(1))], price_mode="synthetic_adjusted"
        )


def test_no_trades_ratios_are_null_and_no_false_return_periods() -> None:
    result = run_backtest(bars(), lambda h, p: [], price_mode="synthetic_adjusted")
    metrics = evaluate(result)
    assert metrics.cumulative_return == metrics.annualized_return == 0
    assert metrics.sharpe is metrics.sortino is metrics.win_rate is metrics.profit_factor is None
    assert metrics.annualized_volatility == metrics.gross_two_way_turnover == 0
    one = run_backtest(bars().iloc[:1], scheduled, price_mode="synthetic_adjusted")
    assert evaluate(one).annualized_volatility is None
    assert one.orders[0].status == "EXPIRED"
    with pytest.raises(ValueError):
        evaluate(replace(result, snapshots=()))


def test_sells_precede_buys_for_deterministic_cash_reuse() -> None:
    frame = bars()
    second = frame.copy()
    second["symbol"] = "MSFT"
    frame = pd.concat([frame, second])

    def switch(history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
        if history.timestamp.nunique() == 1:
            return [Intent("AAPL", Side.BUY, D(5))]
        if history.timestamp.nunique() == 2:
            return [Intent("MSFT", Side.BUY, D(5)), Intent("AAPL", Side.SELL, D(5))]
        return []

    result = run_backtest(
        frame, switch, price_mode="synthetic_adjusted", initial_cash=D(60), costs=FREE
    )
    assert [f.order.side for f in result.ledger.fills] == [Side.BUY, Side.SELL, Side.BUY]
    assert result.ledger.positions[0].symbol == "MSFT"


def test_open_drawdown_is_separate_from_close_drawdown() -> None:
    frame = bars()
    frame.loc[2, "open"] = 1
    frame.loc[2, "low"] = 1
    result = run_backtest(
        frame,
        lambda h, p: [Intent("AAPL", Side.BUY, D(5))] if h.timestamp.nunique() == 1 else [],
        price_mode="synthetic_adjusted",
        costs=FREE,
        initial_cash=D(100),
    )
    metrics = evaluate(result)
    assert metrics.maximum_sampled_event_drawdown > metrics.maximum_drawdown

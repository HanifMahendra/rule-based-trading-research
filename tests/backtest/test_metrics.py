"""Independent numerical oracles for each declared metric convention."""

import math
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from statistics import mean, stdev

import pytest

from trading_agent.backtest.accounting import Costs, Disposal, Event, Ledger, Phase, Snapshot
from trading_agent.backtest.engine import BacktestResult
from trading_agent.backtest.metrics import evaluate

D = Decimal


def path(values: list[int]) -> BacktestResult:
    snapshots = tuple(
        Snapshot(
            Event(date(2024, 1, 2) + timedelta(days=i), Phase.CLOSE),
            D(value),
            (),
            (),
            D(value),
            D(0),
            D(0),
            D(0),
            D(0),
            D(0),
            D(0),
        )
        for i, value in enumerate(values)
    )
    return BacktestResult(
        "synthetic_adjusted",
        False,
        "fixture",
        "fixture",
        Costs(),
        Ledger.start(D(100)),
        snapshots,
        (),
    )


def test_metrics_against_independent_hand_path() -> None:
    result = path([110, 99, 99, 120])
    returns = [0.1, -0.1, 0, 120 / 99 - 1]
    metrics = evaluate(result, periods_per_year=4)
    assert metrics.annualized_return == pytest.approx(0.2)
    assert metrics.annualized_volatility == pytest.approx(stdev(returns) * 2)
    assert metrics.sharpe == pytest.approx(mean(returns) / stdev(returns) * 2)
    # Downside deviation divides by all FOUR observations, not just the losing day.
    assert metrics.sortino == pytest.approx(mean(returns) / math.sqrt(0.01 / 4) * 2)
    assert metrics.maximum_drawdown == pytest.approx(0.1)


def test_initial_loss_is_in_drawdown_and_disposals_include_breakevens() -> None:
    result = path([80, 90])
    disposals = tuple(
        Disposal(str(i), "AAPL", D(1), pnl) for i, pnl in enumerate([D(10), D(-4), D(0)])
    )
    result = replace(result, ledger=replace(result.ledger, disposals=disposals))
    metrics = evaluate(result)
    assert metrics.maximum_drawdown == pytest.approx(0.2)
    assert metrics.win_rate == pytest.approx(1 / 3)
    assert metrics.profit_factor == pytest.approx(2.5)
    assert metrics.disposal_count == 3


def test_gains_only_have_zero_drawdown_and_undefined_downside_ratio() -> None:
    metrics = evaluate(path([110, 120, 130]))
    assert metrics.maximum_drawdown == 0
    assert metrics.sortino is None
    assert metrics.profit_factor is None


def test_total_loss_is_absorbing_and_external_cash_is_rejected() -> None:
    metrics = evaluate(path([100, 0, 0]))
    assert metrics.cumulative_return == metrics.annualized_return == -1
    assert metrics.maximum_drawdown == 1
    assert metrics.annualized_volatility == pytest.approx(stdev([0, -1, 0]) * math.sqrt(252))
    with pytest.raises(ValueError, match="external cash"):
        evaluate(path([0, 10]))


@pytest.mark.parametrize("periods", [0, -1, True, 1.5])
def test_invalid_annualization(periods: int) -> None:
    with pytest.raises(ValueError):
        evaluate(path([100]), periods)

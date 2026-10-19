from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from trading_agent.mentor.report.metrics import bootstrap_mean_ci, trade_metrics
from trading_agent.mentor.report.walk_forward import select_and_evaluate


def test_metrics_by_hand() -> None:
    net = [2.0, -1.0, -0.1, 1.5, -1.0]
    kinds = ["TP", "SL", "BE", "TP", "SL"]
    m = trade_metrics(np.array(net), kinds, seed=1)
    assert m.trades == 5 and (m.wins, m.losses, m.breakevens) == (2, 2, 1)
    assert m.win_rate == pytest.approx(0.4)
    assert m.expectancy == pytest.approx(sum(net) / 5)
    assert m.avg_win == pytest.approx(1.75)
    assert m.avg_loss == pytest.approx(-(1.0 + 0.1 + 1.0) / 3)
    assert m.profit_factor == pytest.approx(3.5 / 2.1)
    # Cumulative: 2, 1, 0.9, 2.4, 1.4 -> deepest fall from a peak is 1.1 (2 to 0.9).
    assert m.max_drawdown == pytest.approx(1.1)
    payoff = 1.75 / (2.1 / 3)
    assert m.breakeven_win_rate == pytest.approx(1 / (1 + payoff))
    assert m.total_r == pytest.approx(sum(net))
    assert m.ci_low <= m.expectancy <= m.ci_high


def test_metrics_edge_cases() -> None:
    empty = trade_metrics(np.array([]), [], seed=1)
    assert empty.trades == 0 and math.isnan(empty.expectancy) and empty.profit_factor is None
    winners = trade_metrics(np.array([1.0, 2.0]), ["TP", "TP"], seed=1)
    assert winners.profit_factor is None and winners.max_drawdown == 0.0
    assert winners.breakeven_win_rate is None


def test_bootstrap_ci_is_deterministic_and_covers_the_mean() -> None:
    values = np.random.default_rng(3).normal(0.2, 1.0, 400)
    first = bootstrap_mean_ci(values, seed=7)
    assert first == bootstrap_mean_ci(values, seed=7)
    low, high = first
    assert low < values.mean() < high
    standard_error = values.std(ddof=1) / np.sqrt(len(values))
    assert high - low == pytest.approx(2 * 1.96 * standard_error, rel=0.1)
    assert bootstrap_mean_ci(np.array([1.0]), seed=7) == (1.0, 1.0)


def _trades(times: list[str], net: list[float], combo: str) -> pd.DataFrame:
    return pd.DataFrame(
        {"order_time": pd.to_datetime(times, utc=True), "net_r": net, "exit_type": "TP",
         "combo": combo}
    )


def test_walk_forward_selects_on_train_and_scores_on_test() -> None:
    windows = [
        (pd.Timestamp("2024-01-01", tz="UTC"), pd.Timestamp("2024-03-01", tz="UTC"),
         pd.Timestamp("2024-04-01", tz="UTC")),
    ]
    train = ["2024-01-10", "2024-01-20", "2024-02-10"]
    test = ["2024-03-05", "2024-03-20"]
    trades = {
        "a": _trades(train + test, [1.0, 1.0, 1.0, -1.0, -1.0], "a"),
        "b": _trades(train + test, [0.5, 0.5, 0.5, 2.0, 2.0], "b"),
    }
    result = select_and_evaluate(trades, ["a", "b"], windows, min_trades=3)
    (window,) = result.windows
    assert window.chosen == "a" and window.train_trades == 3
    assert list(result.test_trades["net_r"]) == [-1.0, -1.0]
    strict = select_and_evaluate(trades, ["a", "b"], windows, min_trades=4)
    assert strict.windows[0].chosen is None and strict.test_trades.empty
    tie = {"a": trades["b"].assign(combo="a"), "b": trades["b"]}
    assert select_and_evaluate(tie, ["a", "b"], windows, min_trades=3).windows[0].chosen == "a"


def _real_order():  # type: ignore[no-untyped-def]
    from datetime import date

    from test_mentor_state_machine import PARAMS, _market, _placed

    from trading_agent.mentor.backtest.engine import Simulated
    from trading_agent.mentor.periods import EvaluationPeriods
    from trading_agent.mentor.strategy.lifecycle import simulate

    market = _market([(7.2, 7.4, 6.7, 7.0), (7.0, 10.1, 6.9, 9.9)] + [(9.9, 10.0, 9.8, 9.9)] * 40)
    setup = _placed(market)
    periods = EvaluationPeriods(
        evaluation_start=pd.Timestamp("2024-01-01", tz="UTC"),
        evaluation_end=pd.Timestamp("2024-02-01", tz="UTC"),
        holdout_fraction=0.25,
        holdout_start=pd.Timestamp("2024-01-24", tz="UTC"),
        problem_start=pd.Timestamp("2024-02-01", tz="UTC"),
        frozen_on=date(2024, 1, 1),
    )
    real = Simulated(market, setup, simulate(market, setup, PARAMS), "in_sample")
    return real, periods, PARAMS


def test_random_order_at_the_real_candle_reproduces_the_real_trade() -> None:
    from trading_agent.mentor.report.random_entry import _random_setup
    from trading_agent.mentor.strategy.lifecycle import simulate

    real, _, params = _real_order()
    again = _random_setup(real.setup, real.market, real.setup.placed_index)
    assert (again.entry, again.stop, again.target) == pytest.approx(
        (real.setup.entry, real.setup.stop, real.setup.target)
    )
    assert simulate(real.market, again, params).net_r == pytest.approx(real.trade.net_r)


def test_baselines_are_deterministic_and_respect_the_filters() -> None:
    from trading_agent.mentor.report.random_entry import percentile, random_entry_baseline

    real, periods, params = _real_order()
    aligned = random_entry_baseline([real], periods, params, aligned=True, seeds=8)
    assert aligned.orders == 1 and aligned.seeds == 8
    again = random_entry_baseline([real], periods, params, aligned=True, seeds=8)
    np.testing.assert_array_equal(aligned.r_per_order, again.r_per_order)
    loose = random_entry_baseline([real], periods, params, aligned=False, seeds=8)
    assert loose.name.endswith("no bias filter") and len(loose.trades) == 8
    assert percentile(1.0, np.array([0.0, 1.0, 2.0, np.nan])) == pytest.approx(50.0)
    assert math.isnan(percentile(float("nan"), np.array([1.0])))

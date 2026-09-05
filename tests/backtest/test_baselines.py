import json
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from trading_agent.backtest.accounting import Costs, Side
from trading_agent.backtest.baselines import Baseline
from trading_agent.backtest.engine import run_backtest
from trading_agent.backtest.report import compare_baselines, write_report

D = Decimal


def series(prices: list[int]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": "AAPL",
            "timestamp": pd.date_range("2024-01-01", periods=len(prices), tz="UTC"),
            "open": prices,
            "high": prices,
            "low": prices,
            "close": prices,
            "volume": 100,
            "source": "test",
            "adjustment_status": "adjusted",
        }
    )


@pytest.mark.parametrize(
    "name,prices,first_day,side",
    [
        ("buy_hold", [10, 10, 10, 10], 1, Side.BUY),
        ("momentum", [10, 11, 12, 13, 14], 3, Side.BUY),
        ("trend", [10, 11, 12, 13, 14], 3, Side.BUY),
        ("mean_reversion", [10, 10, 5, 5, 6], 3, Side.BUY),
    ],
)
def test_signal_warmup_and_first_execution(
    name: str, prices: list[int], first_day: int, side: Side
) -> None:
    baseline = Baseline(name, lookback=2, long_window=3)  # type: ignore[arg-type]
    result = run_backtest(series(prices), baseline, price_mode="synthetic_adjusted")
    fill = result.ledger.fills[0]
    assert fill.session == series(prices).timestamp.iloc[first_day].date()
    assert fill.order.side == side


def test_buy_hold_no_rebalancing_and_mean_reversion_exits_at_mean() -> None:
    hold = run_backtest(
        series([10, 11, 12, 13]), Baseline("buy_hold"), price_mode="synthetic_adjusted"
    )
    assert len(hold.ledger.fills) == 1
    mean = run_backtest(
        series([10, 10, 5, 5, 6]),
        Baseline("mean_reversion", lookback=2, long_window=3),
        price_mode="synthetic_adjusted",
    )
    assert [f.order.side for f in mean.ledger.fills] == [Side.BUY, Side.SELL]


@pytest.mark.parametrize("name", ["buy_hold", "momentum", "mean_reversion", "trend"])
def test_baseline_future_mutation_and_deterministic_reuse(name: str) -> None:
    original = series([10, 11, 10, 9, 8, 10, 11, 12])
    changed = original.copy()
    changed.loc[6:, ["open", "high", "low", "close"]] *= 10
    strategy = Baseline(name, lookback=2, long_window=3)  # type: ignore[arg-type]
    before = run_backtest(original, strategy, price_mode="synthetic_adjusted")
    after = run_backtest(changed, strategy, price_mode="synthetic_adjusted")
    assert before.snapshots[:12] == after.snapshots[:12]
    assert before == run_backtest(original, strategy, price_mode="synthetic_adjusted")


def test_comparison_round_trip_and_no_overwrite(tmp_path: Path) -> None:
    report = compare_baselines(
        series([10, 10, 10, 10]),
        initial_cash=D(100),
        costs=Costs(),
        price_mode="synthetic_adjusted",
    )
    path = tmp_path / "research.json"
    write_report(report, path)
    restored = json.loads(path.read_text())
    assert restored["production_validation_eligible"] is False
    assert len(restored["runs"]) == 4
    assert restored["runs"][0]["audit"]["ledger"]["initial_cash"] == "100"
    assert len(restored["runs"][0]["audit"]["snapshots"]) == 8
    with pytest.raises(FileExistsError):
        write_report(report, path)


@pytest.mark.parametrize(
    "kwargs", [{"lookback": 0}, {"allocation": D("NaN")}, {"allocation": D(2)}, {"long_window": 2}]
)
def test_invalid_baseline_parameters(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        Baseline("trend", **kwargs)  # type: ignore[arg-type]

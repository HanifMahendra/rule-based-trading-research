from __future__ import annotations

import json
import math
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats  # type: ignore[import-untyped]

from trading_agent.backtest.accounting import Costs, Side, Snapshot
from trading_agent.backtest.baselines import Baseline
from trading_agent.backtest.benchmarks import (
    EqualWeight,
    RandomEntry,
    SignalBaselineV2,
    SingleAssetHold,
    banded_delta,
)
from trading_agent.backtest.comparison import compare_suite_v2, suite_v2
from trading_agent.backtest.engine import Intent, prepare_bars, run_backtest
from trading_agent.backtest.metrics import close_returns, evaluate
from trading_agent.backtest.roundtrips import exposure, round_trip_metrics, round_trips
from trading_agent.backtest.statistics import (
    EULER_GAMMA,
    deflated_sharpe,
    distribution_summary,
    expected_maximum_sharpe,
    percentile_rank,
)

D = Decimal
FREE = Costs(D(0), D(0), D(0))


def four_bars() -> pd.DataFrame:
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


def panel(sessions: int = 160, symbols: tuple[str, ...] = ("AAA", "BBB", "SPY")) -> pd.DataFrame:
    rng = np.random.default_rng(11)
    dates = pd.bdate_range("2022-01-03", periods=sessions, tz="UTC")
    groups = []
    for symbol in symbols:
        close = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, sessions)))
        opens = close * np.exp(rng.normal(0, 0.004, sessions))
        groups.append(
            pd.DataFrame(
                {
                    "symbol": symbol,
                    "timestamp": dates,
                    "open": opens,
                    "high": np.maximum(opens, close) * 1.01,
                    "low": np.minimum(opens, close) * 0.99,
                    "close": close,
                    "volume": 1000,
                    "source": "fixture",
                    "adjustment_status": "adjusted",
                }
            )
        )
    return pd.concat(groups, ignore_index=True)


def test_round_trip_groups_partial_exits_into_one_trade() -> None:
    def scaled(history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
        sells = {2: D(2), 3: D(3)}
        count = history.timestamp.nunique()
        if count == 1:
            return [Intent("AAPL", Side.BUY, D(5))]
        return [Intent("AAPL", Side.SELL, sells[count])] if count in sells else []

    result = run_backtest(
        four_bars(), scaled, price_mode="synthetic_adjusted", initial_cash=D(100), costs=FREE
    )
    trips, still_open = round_trips(result)
    assert still_open == 0 and len(trips) == 1
    trip = trips[0]
    assert (trip.entry_session.isoformat(), trip.exit_session.isoformat()) == (
        "2024-01-03",
        "2024-01-05",
    )
    assert trip.holding_sessions == 2 and trip.fills == 3
    assert trip.pnl == 2 * (9 - 12) + 3 * (11 - 12)
    metrics = round_trip_metrics(result)
    assert metrics.closed == 1 and metrics.win_rate == 0 and metrics.profit_factor == 0
    assert evaluate(result).disposal_count == 2  # v1 counts each partial sale separately


def test_open_round_trips_and_exposure() -> None:
    def hold(history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
        return [Intent("AAPL", Side.BUY, D(1))] if history.timestamp.nunique() == 2 else []

    result = run_backtest(four_bars(), hold, price_mode="synthetic_adjusted", costs=FREE)
    assert round_trips(result) == ((), 1)
    assert round_trip_metrics(result).win_rate is None
    assert exposure(result) == pytest.approx(2 / 4)  # held at the closes of sessions 3 and 4
    assert exposure(result, warmup_sessions=2) == 1
    with pytest.raises(ValueError, match="after the warm-up"):
        exposure(result, warmup_sessions=4)


def test_deflated_sharpe_matches_an_independent_oracle() -> None:
    returns = np.random.default_rng(3).standard_t(5, 750) * 0.01 + 0.0006
    trials = [0.01, 0.03, 0.05, 0.02, 0.04]
    result = deflated_sharpe(returns, trials)
    sharpe = returns.mean() / returns.std(ddof=1)
    variance = np.var(trials, ddof=1)
    sr0 = math.sqrt(variance) * (
        (1 - EULER_GAMMA) * stats.norm.ppf(1 - 1 / 5)
        + EULER_GAMMA * stats.norm.ppf(1 - 1 / (5 * math.e))
    )
    skew = stats.skew(returns, bias=True)
    kurt = stats.kurtosis(returns, fisher=False, bias=True)
    expected = stats.norm.cdf(
        (sharpe - sr0)
        * math.sqrt(len(returns) - 1)
        / math.sqrt(1 - skew * sharpe + (kurt - 1) / 4 * sharpe**2)
    )
    assert result.sharpe == pytest.approx(sharpe)
    assert result.benchmark_sharpe == pytest.approx(sr0)
    assert result.skewness == pytest.approx(skew) and result.kurtosis == pytest.approx(kurt)
    assert result.probability == pytest.approx(expected)
    assert result.deflated_excess == pytest.approx(sharpe - sr0)
    assert result.trials == 5 and result.observations == 750


def test_deflated_sharpe_edge_cases_and_ranks() -> None:
    assert expected_maximum_sharpe([0.2]) == 0.0
    flat = deflated_sharpe(np.zeros(10), [0.1, 0.2])
    assert flat.sharpe is None and flat.probability is None
    assert percentile_rank(2, [1, 2, 3, 4]) == pytest.approx(37.5)
    assert percentile_rank(9, [1, 2]) == 100
    summary = distribution_summary([1.0, 2.0, 3.0])
    assert (summary["count"], summary["p50"], summary["min"]) == (3, 2.0, 1.0)
    with pytest.raises(ValueError):
        percentile_rank(1, [])


@pytest.mark.parametrize(
    ("target", "held", "band", "expected"),
    [
        (D(100), D(0), D("0.1"), D(100)),  # entry always trades
        (D(0), D(50), D("0.1"), D(-50)),  # exit always trades
        (D(100), D(95), D("0.1"), D(0)),  # 5% deviation stays
        (D(100), D(89), D("0.1"), D(11)),  # 11% deviation rebalances
        (D(100), D("90"), D("0.1"), D(0)),  # exactly 10% stays
        (D(100), D(99), D(0), D(1)),  # zero band = v1 daily resizing
        (D(7), D(7), D("0.1"), D(0)),
    ],
)
def test_banded_delta(target: Decimal, held: Decimal, band: Decimal, expected: Decimal) -> None:
    assert banded_delta(target, held, band) == expected


@pytest.mark.parametrize("name", ["momentum", "mean_reversion", "trend"])
def test_v2_with_zero_band_reproduces_v1_exactly(name: str) -> None:
    v1 = run_backtest(panel(), Baseline(name), price_mode="synthetic_adjusted")  # type: ignore[arg-type]
    v2 = run_backtest(
        panel(),
        SignalBaselineV2(name, rebalance_band=D(0)),  # type: ignore[arg-type]
        price_mode="synthetic_adjusted",
    )
    assert v2.ledger == v1.ledger and v2.snapshots == v1.snapshots


def test_band_reduces_trading_and_versions_differ() -> None:
    v1 = run_backtest(panel(), Baseline("trend"), price_mode="synthetic_adjusted")
    v2 = run_backtest(panel(), SignalBaselineV2("trend"), price_mode="synthetic_adjusted")
    assert 0 < len(v2.ledger.fills) < len(v1.ledger.fills)
    assert SignalBaselineV2("trend").version.startswith("trend-v2:")
    assert SignalBaselineV2("trend").version.endswith(":band0.10")
    assert [
        SignalBaselineV2(n).warmup_sessions for n in ("momentum", "trend", "mean_reversion")
    ] == [
        20,
        49,
        19,
    ]
    with pytest.raises(ValueError):
        SignalBaselineV2("trend", rebalance_band=D(1))


def test_single_asset_hold_and_equal_weight_benchmarks() -> None:
    hold = run_backtest(panel(), SingleAssetHold("SPY"), price_mode="synthetic_adjusted")
    assert [(f.order.symbol, f.order.side) for f in hold.ledger.fills] == [("SPY", Side.BUY)]
    assert SingleAssetHold("SPY").version == "spy_hold-v1:a0.90"
    with pytest.raises(ValueError, match="not in the panel"):
        run_backtest(panel(), SingleAssetHold("QQQ"), price_mode="synthetic_adjusted")
    equal = run_backtest(panel(), EqualWeight(), price_mode="synthetic_adjusted")
    first = {
        f.order.symbol for f in equal.ledger.fills if f.session == equal.ledger.fills[0].session
    }
    assert first == {"AAA", "BBB", "SPY"}
    assert len(equal.ledger.fills) < 3 * 40  # far from daily resizing


def test_random_entry_is_deterministic_order_independent_and_single_run() -> None:
    def fills(frame: pd.DataFrame, seed: int) -> list[tuple[str, str, Decimal]]:
        strategy = RandomEntry(seed, exposure=0.5, mean_holding_sessions=5, warmup_sessions=10)
        result = run_backtest(frame, strategy, price_mode="synthetic_adjusted")
        return [(f.order.symbol, f.session.isoformat(), f.quantity) for f in result.ledger.fills]

    first = fills(panel(), 7)
    assert first == fills(panel(), 7)
    assert first != fills(panel(), 8)
    assert min(session for _, session, _ in first) > "2022-01-14"  # warm-up never trades
    # Adding an unrelated symbol leaves each symbol's random stream unchanged.
    larger = fills(panel(symbols=("AAA", "BBB", "SPY", "ZZZ")), 7)
    sessions = lambda rows, s: [d for symbol, d, _ in rows if symbol == s]  # noqa: E731
    assert sessions(first, "AAA") == sessions(larger, "AAA")
    strategy = RandomEntry(1, exposure=0.5, mean_holding_sessions=5)
    run_backtest(panel(), strategy, price_mode="synthetic_adjusted")
    with pytest.raises(ValueError, match="new instance"):
        run_backtest(panel(), strategy, price_mode="synthetic_adjusted")


def test_random_entry_matches_target_exposure() -> None:
    frame = panel(sessions=1200, symbols=("AAA", "BBB"))
    for target, holding in ((0.3, 10.0), (0.8, 2.0)):  # second case caps entry at 1
        model = RandomEntry(3, exposure=target, mean_holding_sessions=holding)
        assert model.entry_probability / (
            model.entry_probability + model.exit_probability
        ) == pytest.approx(target)
        result = run_backtest(frame, model, price_mode="synthetic_adjusted")
        assert exposure(result) == pytest.approx(target, abs=0.05)
    assert RandomEntry(0, exposure=1.0, mean_holding_sessions=3).exit_probability == 0
    for bad in ({"exposure": 1.5}, {"mean_holding_sessions": 0.5}, {"seed": -1}):
        kwargs = {"seed": 0, "exposure": 0.5, "mean_holding_sessions": 2.0, **bad}
        with pytest.raises(ValueError):
            RandomEntry(**kwargs)  # type: ignore[arg-type]


def test_suite_contents_are_asset_agnostic() -> None:
    labels = [c.label for c in suite_v2(["AAA", "SPY"])]
    assert labels == [
        "buy_hold-v1",
        "spy_hold-v1",
        "equal_weight-v1",
        "momentum-v1",
        "mean_reversion-v1",
        "trend-v1",
        "momentum-v2",
        "mean_reversion-v2",
        "trend-v2",
    ]
    assert "spy_hold-v1" not in [c.label for c in suite_v2(["BTCUSDT", "ETHUSDT"])]
    assert [c.label for c in suite_v2(["BTCUSDT"], "BTCUSDT")][1] == "btcusdt_hold-v1"


def test_comparison_reports_distributions_and_logs_every_experiment(tmp_path: Path) -> None:
    log = tmp_path / "log.jsonl"
    kwargs = {
        "initial_cash": D(100000),
        "costs": Costs(),
        "price_mode": "synthetic_adjusted",
        "seeds": 4,
        "include_audit": False,
    }
    serial = compare_suite_v2(panel(), workers=1, experiment_log=log, **kwargs)  # type: ignore[arg-type]
    parallel = compare_suite_v2(panel(), workers=2, **kwargs)  # type: ignore[arg-type]
    assert [r["random_entry"].get("draws") for r in serial["runs"]] == [
        r["random_entry"].get("draws") for r in parallel["runs"]
    ]
    assert serial["evaluation_scope"] == "FULL_PERIOD_IN_SAMPLE_RESEARCH_NOT_WALK_FORWARD_OOS"
    assert serial["trials_for_deflated_sharpe"] == 9
    by_label = {r["label"]: r for r in serial["runs"]}
    assert by_label["buy_hold-v1"]["random_entry"]["applicable"] is False
    momentum = by_label["momentum-v2"]["random_entry"]
    assert momentum["applicable"] and len(momentum["draws"]) == 4
    assert 0 <= momentum["percentile"]["sharpe"] <= 100
    assert momentum["profile"]["rebalance_band"] == D("0.10")
    assert by_label["momentum-v1"]["random_entry"]["profile"]["rebalance_band"] == 0
    assert "audit" not in by_label["trend-v1"]
    assert all("audit" not in draw for draw in momentum["draws"])  # summary stats per seed only
    gate = by_label["buy_hold-v1"]["edge_gate_criteria"]
    assert gate["counts_as_edge_gate"] is False and gate["sharpe_percentile_above_95"] is False
    assert gate["both_criteria_met"] is False
    entries = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(entries) == 9 and {e["status"] for e in entries} == {"SUCCEEDED"}
    assert {e["experiment_id"] for e in entries} == {serial["experiment_id"]}
    json.dumps(serial, default=str, allow_nan=False)


def test_failed_comparison_is_logged(tmp_path: Path) -> None:
    log = tmp_path / "log.jsonl"
    broken = prepare_bars(panel())
    broken["adjustment_status"] = "raw"
    with pytest.raises(ValueError):
        compare_suite_v2(
            broken,
            initial_cash=D(1000),
            costs=Costs(),
            price_mode="synthetic_adjusted",
            seeds=1,
            experiment_log=log,
        )
    entries = [json.loads(line) for line in log.read_text().splitlines()]
    assert entries[-1]["status"] == "FAILED" and entries[-1]["error_type"] == "ValueError"
    with pytest.raises(ValueError, match="seed"):
        compare_suite_v2(
            panel(), initial_cash=D(1000), costs=Costs(), price_mode="synthetic_adjusted", seeds=0
        )


def test_close_returns_feed_metrics_consistently() -> None:
    result = run_backtest(panel(), Baseline("trend"), price_mode="synthetic_adjusted")
    returns = close_returns(result)
    metrics = evaluate(result)
    assert len(returns) == metrics.daily_periods
    assert metrics.sharpe == pytest.approx(returns.mean() / returns.std(ddof=1) * math.sqrt(252))


def test_random_entry_audit_is_explicit_opt_in() -> None:
    report = compare_suite_v2(
        panel(sessions=70),
        initial_cash=D(100000),
        costs=Costs(),
        price_mode="synthetic_adjusted",
        seeds=1,
        include_audit=False,
        random_entry_audit=True,
    )
    draws = [r["random_entry"]["draws"] for r in report["runs"] if r["random_entry"]["applicable"]]
    assert draws and all("audit" in draw for group in draws for draw in group)


def test_high_dsr_without_beating_random_is_labeled_exposure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import trading_agent.backtest.comparison as comparison

    monkeypatch.setattr(comparison, "DSR_THRESHOLD", 0.0)  # force the DSR criterion to pass
    report = compare_suite_v2(
        panel(sessions=70),
        initial_cash=D(100000),
        costs=Costs(),
        price_mode="synthetic_adjusted",
        seeds=2,
        include_audit=False,
    )
    gate = {r["label"]: r["edge_gate_criteria"] for r in report["runs"]}["buy_hold-v1"]
    assert gate["deflated_sharpe_at_least_0_95"] and not gate["both_criteria_met"]
    assert "not skill" in gate["interpretation"]


def test_worker_thread_environment_is_restored(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    from trading_agent.backtest.comparison import THREAD_ENV, _single_threaded_workers

    monkeypatch.setenv("OMP_NUM_THREADS", "8")
    monkeypatch.delenv("MKL_NUM_THREADS", raising=False)
    with _single_threaded_workers():
        assert all(os.environ[name] == "1" for name in THREAD_ENV)
    assert os.environ["OMP_NUM_THREADS"] == "8" and "MKL_NUM_THREADS" not in os.environ

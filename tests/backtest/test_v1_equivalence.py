"""The performance work must not change any v1 result. Legacy logic is copied verbatim here."""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import replace
from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal, localcontext

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from trading_agent.backtest.accounting import (
    CONTEXT,
    ZERO,
    Costs,
    Event,
    Fill,
    Ledger,
    Order,
    Phase,
    RejectedFill,
    Side,
    Snapshot,
)
from trading_agent.backtest.baselines import Baseline, baseline_suite
from trading_agent.backtest.engine import Intent, prepare_bars, run_backtest
from trading_agent.backtest.report import _encode, compare_baselines

D = Decimal
START = date(2024, 1, 1)


def legacy_checks(ledger: Ledger, fill: Fill) -> str | None:
    """Pre-mutation decisions of the v1 `Ledger.apply` history scan."""
    for previous in ledger.fills:
        if previous.id == fill.id:
            if previous != fill:
                return "Conflicting fill ID"
            return "replay"
        if previous.order.id == fill.order.id and previous.order != fill.order:
            return "Conflicting order ID"
    event = Event(fill.session, Phase.OPEN)
    if ledger.last_event is not None and event < ledger.last_event:
        return "Out-of-order fill"
    filled = sum((f.quantity for f in ledger.fills if f.order.id == fill.order.id), ZERO)
    if filled + fill.quantity > fill.order.quantity:
        return "Cumulative fills exceed order quantity"
    return None


def outcome(ledger: Ledger, fill: Fill) -> tuple[str, Ledger | None]:
    try:
        result = ledger.apply(fill)
    except RejectedFill as exc:
        return f"rejected:{exc}", None
    except ValueError as exc:
        return str(exc), None
    return ("replay" if result is ledger else "applied"), result


def test_indexed_ledger_matches_history_scan_including_branches() -> None:
    rng = random.Random(20261018)
    lineage = [Ledger.start(D(1_000_000))]
    orders: list[Order] = []
    fills: list[Fill] = []
    observed: set[str] = set()
    for step in range(600):
        base = rng.choice(lineage[-3:]) if rng.random() < 0.2 else lineage[-1]  # branch at times
        session = START + timedelta(days=2 + step)
        choice = rng.random()
        if fills and choice < 0.15:
            fill = rng.choice(fills)  # exact replay or replay on a branch that lacks it
        elif fills and choice < 0.25:
            fill = replace(rng.choice(fills), fee=D("0.123"))  # conflicting fill content
        elif orders and choice < 0.35:
            old = rng.choice(orders)
            fill = Fill(
                f"f{step}",
                replace(old, quantity=old.quantity + 1),
                session,
                D(1),
                D(10),
                D(10),
                ZERO,
            )  # conflicting order content
        elif orders and choice < 0.6:
            order = rng.choice(orders)  # additional partial fill, sometimes too large
            fill = Fill(f"f{step}", order, session, D(rng.randint(1, 4)), D(10), D(10), ZERO)
        else:
            order = Order(f"o{step}", rng.choice(["AAA", "BBB"]), Side.BUY, D(6), START)
            orders.append(order)
            fill = Fill(f"f{step}", order, session, D(rng.randint(1, 6)), D(10), D(10), ZERO)
        expected = legacy_checks(base, fill)
        actual, result = outcome(base, fill)
        observed.add(actual)
        if expected is None:
            assert actual == "applied" or actual.startswith("rejected")
        else:
            assert actual == expected
        if result is not None and result is not base:
            fills.append(fill)
            lineage.append(result)
            assert result.fills == (*base.fills, fill)
    assert len(lineage) > 100
    assert {
        "applied",
        "replay",
        "Conflicting fill ID",
        "Conflicting order ID",
        "Out-of-order fill",
        "Cumulative fills exceed order quantity",
    } <= observed


def legacy_baseline_call(
    baseline: Baseline, history: pd.DataFrame, portfolio: Snapshot
) -> list[Intent]:
    """Verbatim v1 `Baseline.__call__` symbol selection by boolean mask."""
    if baseline.name == "buy_hold" and history.timestamp.nunique() != 1:
        return []
    positions = {p.symbol: p.quantity for p in portfolio.positions}
    symbols = sorted(history.symbol.unique())
    intents: list[Intent] = []
    with localcontext(CONTEXT):
        sleeve = portfolio.equity * baseline.allocation / len(symbols)
        for symbol in symbols:
            close = history.loc[history.symbol == symbol, "close"]
            current = Decimal(str(close.iloc[-1]))
            held = positions.get(symbol, ZERO)
            if baseline.name == "buy_hold":
                active = True
            elif baseline.name == "momentum":
                active = len(close) > baseline.lookback and current > Decimal(
                    str(close.iloc[-baseline.lookback - 1])
                )
            elif baseline.name == "trend":
                active = (
                    len(close) >= baseline.long_window
                    and close.iloc[-baseline.lookback :].mean()
                    > close.iloc[-baseline.long_window :].mean()
                )
            else:
                if len(close) < baseline.lookback:
                    active = False
                else:
                    average = Decimal(str(close.iloc[-baseline.lookback :].mean()))
                    active = (
                        current < average
                        if held
                        else current < average * (1 - baseline.reversion_threshold)
                    )
            target = (
                (sleeve / current).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
                if active
                else ZERO
            )
            delta = target - held
            if delta:
                intents.append(Intent(symbol, Side.BUY if delta > 0 else Side.SELL, abs(delta)))
    return intents


def panel(seed: int = 5, sessions: int = 140) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=sessions, tz="UTC")
    groups = []
    for symbol in ("AAA", "BBB", "CCC"):
        close = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, sessions)))
        opens = close * np.exp(rng.normal(0, 0.005, sessions))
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


def test_engine_history_and_baseline_decisions_match_v1() -> None:
    bars = prepare_bars(panel())
    seen: list[pd.DataFrame] = []

    def recorder(history: pd.DataFrame, portfolio: Snapshot) -> list[Intent]:
        seen.append(history)
        expected = bars.loc[bars["timestamp"] <= history.timestamp.max()].copy(deep=True)
        assert_frame_equal(history, expected)  # index type may differ; values must not
        for baseline in baseline_suite():
            assert baseline(history, portfolio) == legacy_baseline_call(
                baseline, history, portfolio
            )
            shuffled = history.sample(frac=1, random_state=len(seen))
            assert baseline(shuffled, portfolio) == legacy_baseline_call(
                baseline, shuffled, portfolio
            )
        return []

    run_backtest(panel(), recorder, price_mode="synthetic_adjusted")
    assert len(seen) == 140


# SHA256 of the v1 comparison report for `panel()` produced by the pre-optimization code at
# commit fb45965 (before Step 4). Any change in v1 behavior or report bytes breaks this.
V1_REPORT_SHA256 = "31329c9673e37e3ad4d7b2e8af3cb33dc8f4504db86684de0e3033de969edaad"


def test_v1_comparison_report_bytes_are_unchanged() -> None:
    report = compare_baselines(
        panel(),
        initial_cash=D(100000),
        costs=Costs(D(1), D(5), D(0)),
        price_mode="synthetic_adjusted",
    )
    encoded = json.dumps(report, default=_encode, allow_nan=False, sort_keys=True, indent=2)
    assert hashlib.sha256(encoded.encode()).hexdigest() == V1_REPORT_SHA256


@pytest.mark.parametrize("name", ["momentum", "trend"])
def test_fill_index_survives_replace_and_reports(name: str) -> None:
    result = run_backtest(panel(), Baseline(name), price_mode="synthetic_adjusted")  # type: ignore[arg-type]
    copy = replace(result.ledger)  # a plain dataclass copy has no cached index
    assert copy == result.ledger
    assert "_fill_index" not in copy.__dict__
    if result.ledger.fills:
        replay = result.ledger.fills[-1]
        assert copy.apply(replay) is copy  # rebuilt index still recognizes an exact replay

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from detector_helpers import bar, make

from trading_agent.mentor.backtest import engine
from trading_agent.mentor.backtest.engine import run_backtest
from trading_agent.mentor.backtest.runs import (
    MarketCache,
    code_version,
    counts,
    load_grid,
    params_id,
    write_run,
)
from trading_agent.mentor.detectors.sweep import Sweep
from trading_agent.mentor.periods import EvaluationPeriods, load_periods, load_preregistered
from trading_agent.mentor.strategy.lifecycle import Trade
from trading_agent.mentor.strategy.params import SetupParams
from trading_agent.mentor.strategy.setup import Setup

CONFIG = Path(__file__).resolve().parents[2] / "configs" / "mentor" / "xauusd.toml"
C1H = make([bar(5, 9)] * 200, bar="1h")  # 2024-01-08 00:00 to 2024-01-16 07:00 UTC
PERIODS = EvaluationPeriods(
    evaluation_start=pd.Timestamp("2024-01-08", tz="UTC"),
    evaluation_end=pd.Timestamp("2024-01-16", tz="UTC"),
    holdout_fraction=0.25,
    holdout_start=pd.Timestamp("2024-01-14", tz="UTC"),  # candles 144 and later
    problem_start=pd.Timestamp("2024-01-16", tz="UTC"),
    frozen_on=date(2024, 1, 1),
)
REGISTERED = replace(PERIODS, holdout_registered=(SetupParams(),))
# Spec R-V8: the four parameter sets the holdout may evaluate.
R_V8_IDS = {"d6b2f7e9eb7f", "cd8e10ef5830", "9be589245a3a", "0cf33d60a374"}


@dataclass
class _Market:
    side: str
    c5: Any


def _setup(side: str, placed: int | None, penetration: int, reason: str = "placed") -> Setup:
    sweep = Sweep(4.0, penetration - 3, penetration, penetration, "TBS", 3.8, penetration)
    return Setup(
        side=side,
        sweep=sweep,
        status="placed" if placed is not None else "rejected",
        reason=reason,
        decided_index=placed if placed is not None else penetration + 1,
        placed_index=placed,
        entry=6.8 if placed is not None else None,
        stop=3.8 if placed is not None else None,
        target=10.0 if placed is not None else None,
        rr=1.0 if placed is not None else None,
    )


def _run(monkeypatch: pytest.MonkeyPatch, setups: dict[str, list[Setup]], ends: dict[int, int],
         approval: str | None = None) -> Any:
    markets = [_Market("long", C1H), _Market("short", C1H.mirror())]
    monkeypatch.setattr(engine, "build_setups", lambda market, params: setups[market.side])

    def fake_simulate(market: Any, setup: Setup, params: Any) -> Trade:
        end = ends[setup.placed_index]  # type: ignore[index]
        return Trade(setup, "filled", "TP", end, setup.placed_index, None, end, 10.0, "TP",
                     None, 1.0, 0.1, 0.9)

    monkeypatch.setattr(engine, "simulate", fake_simulate)
    return run_backtest(markets, SetupParams(), REGISTERED, holdout_approval=approval)  # type: ignore[arg-type]


def test_one_position_at_a_time_in_placement_order(monkeypatch: pytest.MonkeyPatch) -> None:
    setups = {
        "long": [_setup("long", 10, 5), _setup("long", 15, 12), _setup("long", 21, 18)],
        "short": [_setup("short", 21, 19), _setup("short", None, 30, "no_context")],
    }
    result = _run(monkeypatch, setups, {10: 20, 21: 25})
    by_time = [(r.side, r.status, r.order_time) for r in result.records if r.order_time is not None]
    assert [(side, status) for side, status, _ in by_time] == [
        ("long", "filled"),
        ("long", "skipped_busy"),  # placed at 15 while the first trade lasts until 20
        ("long", "filled"),  # placed at 21: free again; the long sweep came first
        ("short", "skipped_busy"),  # same placement candle, later penetration
    ]
    rejected = [r for r in result.records if r.status == "rejected"]
    assert [(r.side, r.reason) for r in rejected] == [("short", "no_context")]


def test_short_records_use_instrument_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    mirrored = _setup("short", 10, 5)
    result = _run(monkeypatch, {"long": [], "short": [mirrored]}, {10: 12})
    (record,) = result.records
    prices = (record.entry, record.stop, record.target, record.exit_price)
    assert prices == (-6.8, -3.8, -10.0, -10.0)
    assert record.order_time == C1H.close_time[10]


def test_holdout_is_dropped_without_approval(monkeypatch: pytest.MonkeyPatch) -> None:
    setups = {"long": [_setup("long", 20, 15), _setup("long", 150, 145)], "short": []}
    hidden = _run(monkeypatch, setups, {20: 22, 150: 155})
    assert [r.period for r in hidden.records] == ["in_sample"]
    assert not hidden.holdout_included
    shown = _run(monkeypatch, setups, {20: 22, 150: 155}, approval="owner, 2026-10-20")
    assert [r.period for r in shown.records] == ["in_sample", "holdout"]
    assert shown.holdout_included
    blank = _run(monkeypatch, setups, {20: 22, 150: 155}, approval="   ")
    assert not blank.holdout_included
    assert counts(shown) == {"holdout": {"filled:TP": 1}, "in_sample": {"filled:TP": 1}}


def test_mandatory_grid_has_48_runs_and_bad_grids_fail(tmp_path: Path) -> None:
    variants = load_grid(CONFIG, "mandatory")
    assert len(variants) == 48
    assert {v.spread for v in variants} == {0.2, 0.3, 0.5}
    assert {v.cancel_c for v in variants} == {"off", "any"}
    assert len(load_grid(CONFIG, "walk_forward")) == 81
    assert len({params_id(v) for v in variants}) == 48
    with pytest.raises(ValueError, match="Unknown grid"):
        load_grid(CONFIG, "nope")
    bad = tmp_path / "bad.toml"
    bad.write_text('[grids.x]\nsweep_variant = ["TS_only"]\n', encoding="utf-8")
    with pytest.raises(ValueError, match="sweep_variant"):
        load_grid(bad, "x")
    bad.write_text("[grids.x]\ncolour = [1]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown parameters"):
        load_grid(bad, "x")


def test_write_run_creates_files_and_logs_a_trial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = _run(monkeypatch, {"long": [_setup("long", 10, 5)], "short": []}, {10: 12})
    log = tmp_path / "log.jsonl"
    directory = write_run(result, tmp_path / "runs", {"data": "x"}, log)
    frame = pd.read_csv(directory / "setups.csv")
    assert frame.loc[0, "status"] == "filled"
    assert frame.loc[0, "order_wib"].endswith("+07:00")
    summary = json.loads((directory / "run.json").read_text(encoding="utf-8"))
    assert summary["holdout_included"] is False
    assert summary["params"]["cancel_c"] == "off"
    (entry,) = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert entry["run_id"] == summary["run_id"] and entry["output"] == str(directory)


def test_market_cache_reuses_preparation(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    monkeypatch.setattr(
        "trading_agent.mentor.backtest.runs.prepare_market",
        lambda c5, c4, c1, params: calls.append(1) or ("long", "short"),
    )
    cache = MarketCache(C1H, C1H, C1H)
    cache.get(SetupParams(spread=0.2))
    cache.get(SetupParams(spread=0.5, cancel_c="any"))
    cache.get(SetupParams(k=2))
    assert len(calls) == 2


def test_code_version_outside_git(tmp_path: Path) -> None:
    assert code_version(tmp_path)["commit"] == "unknown"


def test_holdout_preregistration_is_exact() -> None:
    from trading_agent.mentor.backtest.runs import require_preregistered

    registered = load_preregistered(CONFIG)
    assert {params_id(p) for p in registered} == R_V8_IDS
    assert load_periods(CONFIG).holdout_registered == registered
    assert len(registered) == 4
    assert {(p.sweep_variant, p.context_1h) for p in registered} == {
        ("ANY", True), ("ANY", False), ("TBS_only", True), ("TBS_only", False),
    }
    assert all(p.cancel_a and p.cancel_c == "off" and p.spread == 0.30 for p in registered)
    for params in registered:
        require_preregistered(params, registered)
    for other in (SetupParams(spread=0.2), SetupParams(min_rr=2.0), SetupParams(cancel_c="any")):
        with pytest.raises(PermissionError, match="not pre-registered"):
            require_preregistered(other, registered)


def test_cli_refuses_a_holdout_run_of_an_unregistered_grid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from trading_agent.cli import main
    from trading_agent.mentor.data import loader

    monkeypatch.setattr(loader.pd, "read_csv", lambda *a, **k: pytest.fail("data was read"))
    monkeypatch.setattr(
        "sys.argv",
        ["sia", "mentor-backtest", str(tmp_path / "x.csv"), "--source-timezone", "UTC",
         "--config", str(CONFIG), "--grid", "mandatory", "--include-holdout", "owner ok"],
    )
    with pytest.raises(PermissionError, match="not pre-registered"):
        main()


def _guarded_markets(monkeypatch: pytest.MonkeyPatch) -> list[_Market]:
    monkeypatch.setattr(
        engine, "build_setups", lambda market, params: pytest.fail("setups were built")
    )
    return [_Market("long", C1H), _Market("short", C1H.mirror())]


@pytest.mark.parametrize(
    "params",
    [SetupParams(spread=0.2), SetupParams(min_rr=2.0), SetupParams(cancel_c="any"),
     SetupParams(sweep_variant="TBS_only", timeout_n=24)],
)
def test_run_backtest_refuses_an_unregistered_holdout_run(
    monkeypatch: pytest.MonkeyPatch, params: SetupParams
) -> None:
    markets = _guarded_markets(monkeypatch)
    periods = load_periods(CONFIG)
    with pytest.raises(PermissionError, match="not pre-registered"):
        run_backtest(markets, params, periods, holdout_approval="owner ok")  # type: ignore[arg-type]


def test_run_backtest_refuses_an_approval_without_a_registration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    markets = _guarded_markets(monkeypatch)
    with pytest.raises(PermissionError, match="not pre-registered"):
        run_backtest(markets, SetupParams(), PERIODS, holdout_approval="owner ok")  # type: ignore[arg-type]


def test_run_backtest_without_approval_runs_any_parameter_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    markets = [_Market("long", C1H), _Market("short", C1H.mirror())]
    monkeypatch.setattr(engine, "build_setups", lambda market, params: [])
    result = run_backtest(markets, SetupParams(spread=0.2), load_periods(CONFIG))  # type: ignore[arg-type]
    assert not result.holdout_included


def test_run_backtest_accepts_a_registered_holdout_run(monkeypatch: pytest.MonkeyPatch) -> None:
    markets = [_Market("long", C1H), _Market("short", C1H.mirror())]
    monkeypatch.setattr(engine, "build_setups", lambda market, params: [])
    periods = load_periods(CONFIG)
    for params in periods.holdout_registered:
        result = run_backtest(markets, params, periods, holdout_approval="owner ok")  # type: ignore[arg-type]
        assert result.holdout_included and result.records == ()

"""Baseline suite v2 comparison with matched random-entry distributions.

For every strategy with entry timing, ``seeds`` random-entry runs are matched to its
post-warm-up exposure, mean round-trip holding period, warm-up and rebalancing band. The
strategy is then ranked within that distribution. Hold benchmarks have no entry timing to
randomize and are reported without a percentile. Every named variant counts as a trial for
the Deflated Sharpe Ratio. All of this is full-period, in-sample, long-only research on the
supplied panel. It is NOT the walk-forward out-of-sample edge gate of `RULES.md`.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd

from trading_agent.artifacts import encode_json_value
from trading_agent.backtest.accounting import ZERO, Costs
from trading_agent.backtest.baselines import Baseline
from trading_agent.backtest.benchmarks import (
    DEFAULT_BAND,
    EqualWeight,
    RandomEntry,
    SignalBaselineV2,
    SignalName,
    SingleAssetHold,
)
from trading_agent.backtest.engine import BacktestResult, Strategy, run_backtest
from trading_agent.backtest.metrics import close_returns, evaluate
from trading_agent.backtest.roundtrips import exposure, round_trip_metrics
from trading_agent.backtest.statistics import (
    deflated_sharpe,
    distribution_summary,
    percentile_rank,
    sharpe_per_period,
)
from trading_agent.governance import DatasetTier

SUITE_VERSION = "baselines-v2"
GATE_PERCENTILE = 95.0  # random-entry Sharpe percentile must exceed this ...
DSR_THRESHOLD = 0.95  # ... AND the Deflated Sharpe Ratio must reach this (RULES.md rule 17)


@dataclass(frozen=True)
class Candidate:
    label: str
    version: str
    strategy: Strategy
    parameters: dict[str, Any]
    warmup_sessions: int | None  # None: no entry timing to randomize
    rebalance_band: Decimal


def _v1_warmup(baseline: Baseline) -> int:
    if baseline.name == "momentum":
        return baseline.lookback
    if baseline.name == "trend":
        return baseline.long_window - 1
    return baseline.lookback - 1


def suite_v2(symbols: Sequence[str], hold_symbol: str | None = "SPY") -> tuple[Candidate, ...]:
    def named(label: str, strategy: Any, warmup: int | None, band: Decimal) -> Candidate:
        return Candidate(label, strategy.version, strategy, asdict(strategy), warmup, band)

    candidates = [named("buy_hold-v1", Baseline("buy_hold"), None, ZERO)]
    if hold_symbol is not None and hold_symbol in symbols:
        candidates.append(
            named(f"{hold_symbol.lower()}_hold-v1", SingleAssetHold(hold_symbol), None, ZERO)
        )
    candidates.append(named("equal_weight-v1", EqualWeight(), None, DEFAULT_BAND))
    signals: tuple[SignalName, ...] = ("momentum", "mean_reversion", "trend")
    for name in signals:
        v1 = Baseline(name)
        candidates.append(named(f"{name}-v1", v1, _v1_warmup(v1), ZERO))
    for name in signals:
        v2 = SignalBaselineV2(name)
        candidates.append(named(f"{name}-v2", v2, v2.warmup_sessions, DEFAULT_BAND))
    return tuple(candidates)


_WORKER: dict[str, Any] = {}
THREAD_ENV = ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS")


def _init_worker(
    frame: pd.DataFrame, initial_cash: Decimal, costs: Costs, price_mode: str, audit: bool
) -> None:
    _WORKER.update(
        frame=frame, initial_cash=initial_cash, costs=costs, price_mode=price_mode, audit=audit
    )


def _random_run(parameters: dict[str, Any]) -> dict[str, Any]:
    strategy = RandomEntry(**parameters)
    result = run_backtest(
        _WORKER["frame"],
        strategy,
        price_mode=_WORKER["price_mode"],
        initial_cash=_WORKER["initial_cash"],
        costs=_WORKER["costs"],
        strategy_version=strategy.version,
    )
    metrics = evaluate(result)
    trips = round_trip_metrics(result)
    draw: dict[str, Any] = {
        "seed": strategy.seed,
        "cumulative_return": metrics.cumulative_return,
        "annualized_return": metrics.annualized_return,
        "sharpe": metrics.sharpe,
        "maximum_drawdown": metrics.maximum_drawdown,
        "round_trips": trips.closed,
        "realized_exposure": exposure(result, strategy.warmup_sessions),
    }
    if _WORKER["audit"]:  # Explicit opt-in only: full audits of every seed are very large.
        draw["audit"] = asdict(result)
    return draw


def _run_random(
    specs: list[dict[str, Any]],
    frame: pd.DataFrame,
    *,
    initial_cash: Decimal,
    costs: Costs,
    price_mode: str,
    workers: int,
    audit: bool,
) -> list[dict[str, Any]]:
    arguments = (frame, initial_cash, costs, price_mode, audit)
    if workers <= 1:
        _init_worker(*arguments)
        return [_random_run(spec) for spec in specs]
    with (
        _single_threaded_workers(),
        ProcessPoolExecutor(workers, initializer=_init_worker, initargs=arguments) as pool,
    ):
        return list(pool.map(_random_run, specs, chunksize=4))  # order follows specs


@contextmanager
def _single_threaded_workers() -> Iterator[None]:
    """Spawned workers inherit one native math thread each (no BLAS/OpenMP oversubscription).

    Measured on 2026-10-18 with no throughput change; it is kept as a safe default.
    """
    previous = {name: os.environ.get(name) for name in THREAD_ENV}
    os.environ.update(dict.fromkeys(THREAD_ENV, "1"))
    try:
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _rank(value: float | None, values: Sequence[float | None]) -> float | None:
    defined = [v for v in values if v is not None]
    return percentile_rank(value, defined) if value is not None and defined else None


def _summary(values: Sequence[float | None]) -> dict[str, float | int] | None:
    defined = [v for v in values if v is not None]
    return distribution_summary(defined) if defined else None


def append_experiment_log(path: Path, records: Sequence[dict[str, Any]]) -> None:
    """Append-only JSON Lines log of every experiment, including failures."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps(r, default=encode_json_value, sort_keys=True, allow_nan=False) for r in records
    ]
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("".join(line + "\n" for line in lines))


def compare_suite_v2(
    frame: pd.DataFrame,
    *,
    initial_cash: Decimal,
    costs: Costs,
    price_mode: str,
    seeds: int = 200,
    hold_symbol: str | None = "SPY",
    workers: int = 1,
    include_audit: bool = True,
    random_entry_audit: bool = False,
    experiment_log: Path | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run suite v2. Named candidates keep full audits unless ``include_audit`` is False;
    random-entry seeds keep summary statistics only unless ``random_entry_audit`` is True."""
    if seeds < 1:
        raise ValueError("At least one random-entry seed is required")
    started = datetime.now(UTC)
    configuration = {
        "suite": SUITE_VERSION,
        "seeds": seeds,
        "initial_cash": initial_cash,
        "costs": asdict(costs),
        "price_mode": price_mode,
        "hold_symbol": hold_symbol,
    }
    experiment_id = (
        f"{started:%Y%m%dT%H%M%SZ}-"
        + hashlib.sha256(
            json.dumps(configuration, default=encode_json_value, sort_keys=True).encode()
        ).hexdigest()[:12]
    )
    log: list[dict[str, Any]] = []

    def record(**fields: Any) -> None:
        entry = {"experiment_id": experiment_id, "logged_at": datetime.now(UTC).isoformat()}
        entry.update(fields)
        log.append(entry)

    try:
        report = _compare(
            frame,
            initial_cash=initial_cash,
            costs=costs,
            price_mode=price_mode,
            seeds=seeds,
            hold_symbol=hold_symbol,
            workers=workers,
            include_audit=include_audit,
            random_entry_audit=random_entry_audit,
            progress=progress,
            record=record,
        )
    except Exception as exc:
        record(status="FAILED", error_type=type(exc).__name__, error=str(exc)[:1000])
        if experiment_log is not None:
            append_experiment_log(experiment_log, log)
        raise
    report.update(
        experiment_id=experiment_id,
        configuration=configuration,
        started_at=started.isoformat(),
        completed_at=datetime.now(UTC).isoformat(),
    )
    if experiment_log is not None:
        append_experiment_log(experiment_log, log)
    return report


def _compare(
    frame: pd.DataFrame,
    *,
    initial_cash: Decimal,
    costs: Costs,
    price_mode: str,
    seeds: int,
    hold_symbol: str | None,
    workers: int,
    include_audit: bool,
    random_entry_audit: bool,
    progress: Callable[[str], None] | None,
    record: Callable[..., None],
) -> dict[str, Any]:
    symbols = sorted(str(s) for s in frame["symbol"].unique())
    candidates = suite_v2(symbols, hold_symbol)
    results: list[tuple[Candidate, BacktestResult]] = []
    for candidate in candidates:
        result = run_backtest(
            frame,
            candidate.strategy,
            price_mode=price_mode,
            initial_cash=initial_cash,
            costs=costs,
            strategy_version=candidate.version,
        )
        results.append((candidate, result))
        if progress:
            progress(f"named {candidate.label}")
    trial_sharpes = [
        s for s in (sharpe_per_period(close_returns(r)) for _, r in results) if s is not None
    ]
    runs: list[dict[str, Any]] = []
    for candidate, result in results:
        metrics = evaluate(result)
        trips = round_trip_metrics(result)
        run: dict[str, Any] = {
            "label": candidate.label,
            "strategy_version": candidate.version,
            "parameters": candidate.parameters,
            "metrics": asdict(metrics),
            "round_trips": asdict(trips),
            "deflated_sharpe": asdict(deflated_sharpe(close_returns(result), trial_sharpes)),
        }
        if candidate.warmup_sessions is None:
            run["random_entry"] = {
                "applicable": False,
                "reason": "Hold benchmark: no entry timing to randomize",
            }
        else:
            realized = exposure(result, candidate.warmup_sessions)
            sessions = len(result.snapshots) // 2 - candidate.warmup_sessions
            holding = max(1.0, trips.average_holding_sessions or float(sessions))
            profile = {
                "exposure": realized,
                "mean_holding_sessions": holding,
                "warmup_sessions": candidate.warmup_sessions,
                "allocation": Decimal("0.90"),
                "rebalance_band": candidate.rebalance_band,
            }
            specs = [{"seed": seed, **profile} for seed in range(seeds)]
            draws = _run_random(
                specs,
                frame,
                initial_cash=initial_cash,
                costs=costs,
                price_mode=price_mode,
                workers=workers,
                audit=random_entry_audit,
            )
            sharpe_rank = _rank(metrics.sharpe, [d["sharpe"] for d in draws])
            run["random_entry"] = {
                "applicable": True,
                "model": RandomEntry(0, realized, holding, candidate.warmup_sessions).version,
                "profile": profile,
                "seeds": seeds,
                "distribution": {
                    key: _summary([d[key] for d in draws])
                    for key in ("sharpe", "cumulative_return", "maximum_drawdown")
                },
                "percentile": {
                    "sharpe": sharpe_rank,
                    "cumulative_return": _rank(
                        metrics.cumulative_return, [d["cumulative_return"] for d in draws]
                    ),
                    # Lower drawdown is better: rank against the negated distribution.
                    "maximum_drawdown_better_than": _rank(
                        -metrics.maximum_drawdown, [-d["maximum_drawdown"] for d in draws]
                    ),
                },
                "sharpe_above_p95": sharpe_rank is not None and sharpe_rank > GATE_PERCENTILE,
                "draws": draws,
            }
            if progress:
                progress(f"random-entry {candidate.label} ({seeds} seeds)")
        percentile = (
            run["random_entry"]["percentile"]["sharpe"]
            if run["random_entry"]["applicable"]
            else None
        )
        probability = run["deflated_sharpe"]["probability"]
        above = percentile is not None and percentile > GATE_PERCENTILE
        dsr_ok = probability is not None and probability >= DSR_THRESHOLD
        run["edge_gate_criteria"] = {
            # The real gate needs walk-forward out-of-sample data on a target instrument; this
            # full-period in-sample run can only show whether the criteria would be met.
            "counts_as_edge_gate": False,
            "sharpe_percentile_above_95": above,
            "deflated_sharpe_at_least_0_95": dsr_ok,
            "both_criteria_met": above and dsr_ok,
            "interpretation": (
                "high DSR without beating random entry: universe exposure or drift, not skill"
                if dsr_ok and not above
                else None
            ),
        }
        if include_audit:
            run["audit"] = asdict(result)
        runs.append(run)
        record(
            status="SUCCEEDED",
            kind="named_strategy",
            label=candidate.label,
            strategy_version=candidate.version,
            parameters=candidate.parameters,
            data_sha256=result.data_sha256,
            metrics=run["metrics"],
            round_trips=run["round_trips"],
            deflated_sharpe=run["deflated_sharpe"],
            random_entry={k: v for k, v in run["random_entry"].items() if k != "draws"},
            edge_gate_criteria=run["edge_gate_criteria"],
        )
    return {
        "report_version": 2,
        "suite": SUITE_VERSION,
        "production_validation_eligible": False,
        "validation_tier": DatasetTier.RESEARCH_ONLY.value,
        "evaluation_scope": "FULL_PERIOD_IN_SAMPLE_RESEARCH_NOT_WALK_FORWARD_OOS",
        "data_sha256": results[0][1].data_sha256,
        "symbols": symbols,
        "trials_for_deflated_sharpe": len(trial_sharpes),
        "limitations": [
            "Long-only ledger: short-side tests are not supported yet",
            "Full-period in-sample comparison; not the walk-forward out-of-sample edge gate",
            "Synthetic adjusted units; survivor-selected universe; equity testbed only",
            "Next observed open; unlimited liquidity; immediate sale-cash reuse",
            "Deflated Sharpe counts only the named variants in this comparison as trials",
        ],
        "runs": runs,
    }

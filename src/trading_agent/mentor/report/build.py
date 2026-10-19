"""In-sample report of the mentor backtester (spec R-P3 to R-P6, R-V5, R-V7, R-RP1 to R-RP6).

Plan approved by the owner on 2026-10-20:

- main result: the four pre-registered configurations, fixed, without tuning;
- the 48-run mandatory grid as a descriptive comparison;
- walk-forward selection (1 of 81 per training window) as a secondary analysis for the four
  main configurations, next to the fixed configuration on the same test windows;
- random-entry baselines with and without the 4H bias filter (200 seeds per order);
- 95% bootstrap intervals of the expectancy; the total number of trials.

The holdout is never built here: every run is made without a holdout approval.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from trading_agent.artifacts import encode_json_value
from trading_agent.mentor.backtest.engine import RunResult, run_backtest
from trading_agent.mentor.backtest.runs import (
    MarketCache,
    load_grid,
    load_preregistered,
    params_id,
    write_run,
)
from trading_agent.mentor.periods import EvaluationPeriods
from trading_agent.mentor.report.metrics import Metrics, trade_metrics
from trading_agent.mentor.report.random_entry import Baseline, percentile, random_entry_baseline
from trading_agent.mentor.report.walk_forward import WalkForwardResult, select_and_evaluate
from trading_agent.mentor.strategy.params import SetupParams

EXITED = ("TP", "SL", "BE")
SEED = 20261020
MIN_TRAIN_TRADES = 20


def exited_trades(result: RunResult, period: str) -> pd.DataFrame:
    """Exited trades of one period, in exit order."""
    rows = [
        {
            "order_time": r.order_time,
            "exit_time": r.exit_time,
            "net_r": r.net_r,
            "exit_type": r.exit_type,
            "sweep_type": r.sweep_type,
            "side": r.side,
        }
        for r in result.records
        if r.period == period and r.status == "filled" and r.exit_type in EXITED
    ]
    columns = ["order_time", "exit_time", "net_r", "exit_type", "sweep_type", "side"]
    frame = pd.DataFrame(rows, columns=columns)
    return frame.sort_values("exit_time", kind="stable").reset_index(drop=True)


def metrics_of(trades: pd.DataFrame) -> Metrics:
    return trade_metrics(trades["net_r"].to_numpy(dtype=float), list(trades["exit_type"]), SEED)


def label(params: SetupParams) -> str:
    context = "1H context on" if params.context_1h else "1H context off"
    return f"{params.sweep_variant}, {context}"


@dataclass
class RunBook:
    """Runs each distinct parameter set once (by params id) and logs it as a trial."""

    cache: MarketCache
    periods: EvaluationPeriods
    identity: dict[str, Any]
    output_root: Path
    experiment_log: Path
    progress: Callable[[str], None] | None = None
    _results: dict[str, RunResult] | None = None

    def run(self, params: SetupParams, compress: bool = False) -> RunResult:
        if self._results is None:
            self._results = {}
        key = params_id(params)
        if key not in self._results:
            result = run_backtest(self.cache.get(params), params, self.periods)
            if result.holdout_included:
                raise RuntimeError("The report must never include the holdout")
            write_run(result, self.output_root, self.identity, self.experiment_log,
                      compress=compress)
            self._results[key] = result
            if self.progress:
                self.progress(f"run {len(self._results)}: {key}")
        return self._results[key]

    @property
    def distinct_runs(self) -> int:
        return len(self._results or {})


@dataclass(frozen=True)
class MainResult:
    params: SetupParams
    funnel: dict[str, int]
    in_sample: Metrics
    by_sweep_type: dict[str, Metrics]
    by_side: dict[str, Metrics]
    excluded: Metrics
    problem: Metrics
    orders: int
    skipped_busy: int
    aligned: Baseline
    unfiltered: Baseline
    real_r_per_order: float


@dataclass(frozen=True)
class WalkForwardSummary:
    params: SetupParams
    tuned: Metrics
    fixed: Metrics
    result: WalkForwardResult
    chosen_params: dict[str, dict[str, Any]]


def _main(book: RunBook, params: SetupParams, seeds: int) -> MainResult:
    result = book.run(params)
    trades = exited_trades(result, "in_sample")
    records = [r for r in result.records if r.period == "in_sample"]
    funnel = Counter(f"{r.status}:{r.reason}" for r in records)
    orders = sum(1 for s in result.simulated if s.period == "in_sample")
    skipped = funnel.get("skipped_busy:skipped_busy", 0)
    real_r = float(trades["net_r"].sum()) / orders if orders else float("nan")
    return MainResult(
        params=params,
        funnel=dict(funnel.most_common()),
        in_sample=metrics_of(trades),
        by_sweep_type={str(k): metrics_of(g) for k, g in trades.groupby("sweep_type")},
        by_side={str(k): metrics_of(g) for k, g in trades.groupby("side")},
        excluded=metrics_of(exited_trades(result, "excluded")),
        problem=metrics_of(exited_trades(result, "problem")),
        orders=orders,
        skipped_busy=skipped,
        aligned=random_entry_baseline(
            result.simulated, book.periods, params, aligned=True, seeds=seeds
        ),
        unfiltered=random_entry_baseline(
            result.simulated, book.periods, params, aligned=False, seeds=seeds
        ),
        real_r_per_order=real_r,
    )


def _walk_forward(
    book: RunBook, params: SetupParams, config: Path, windows: Sequence[Any]
) -> WalkForwardSummary:
    combos = load_grid(config, "walk_forward", params)
    order = [params_id(combo) for combo in combos]
    trades = {
        params_id(combo): exited_trades(book.run(combo, compress=True), "in_sample")
        for combo in combos
    }
    spans = [(w.train_start, w.test_start, w.test_end) for w in windows]
    tuned = select_and_evaluate(trades, order, spans, MIN_TRAIN_TRADES)
    fixed_all = exited_trades(book.run(params), "in_sample")
    parts = [
        fixed_all[(fixed_all["order_time"] >= s) & (fixed_all["order_time"] < e)]
        for _, s, e in spans
    ]
    fixed = (pd.concat(parts, ignore_index=True) if parts else fixed_all.iloc[0:0]).sort_values(
        "exit_time", kind="stable"
    )
    tuned_sorted = tuned.test_trades.sort_values("exit_time", kind="stable")
    by_id = {params_id(combo): combo for combo in combos}
    chosen = {
        key: {
            "timeout_n": by_id[key].timeout_n,
            "shift_timeout": by_id[key].shift_timeout,
            "context_valid_h": by_id[key].context_valid_h,
            "min_rr": by_id[key].min_rr,
        }
        for key in {w.chosen for w in tuned.windows if w.chosen}
    }
    return WalkForwardSummary(params, metrics_of(tuned_sorted), metrics_of(fixed), tuned, chosen)


@dataclass(frozen=True)
class Report:
    created_utc: str
    identity: dict[str, Any]
    periods: EvaluationPeriods
    main: tuple[MainResult, ...]
    grid: tuple[tuple[SetupParams, Metrics, int], ...]
    walk_forward: tuple[WalkForwardSummary, ...]
    windows: int
    distinct_runs: int
    trials_logged: int
    trials_distinct: int


def count_trials(experiment_log: Path) -> tuple[int, int]:
    """Mentor backtest runs in the experiment log: all entries and distinct parameter sets."""
    if not experiment_log.exists():
        return (0, 0)
    entries = [json.loads(line) for line in experiment_log.read_text("utf-8").splitlines() if line]
    runs = [e for e in entries if e.get("kind") == "mentor_backtest"]
    return (len(runs), len({e["params_id"] for e in runs}))


def build_report(
    cache: MarketCache,
    periods: EvaluationPeriods,
    config: Path,
    identity: dict[str, Any],
    output_root: Path,
    experiment_log: Path,
    *,
    base: SetupParams | None = None,
    seeds: int = 200,
    progress: Callable[[str], None] | None = None,
) -> Report:
    book = RunBook(cache, periods, identity, output_root, experiment_log, progress)
    main_configs = load_preregistered(config, base)
    grid = load_grid(config, "mandatory", base)
    grid_rows = []
    for params in grid:
        result = book.run(params)
        grid_rows.append((params, metrics_of(exited_trades(result, "in_sample")),
                          sum(1 for s in result.simulated if s.period == "in_sample")))
    main = tuple(_main(book, params, seeds) for params in main_configs)
    windows = periods.walk_forward_windows()
    walk = tuple(_walk_forward(book, params, config, windows) for params in main_configs)
    logged, distinct = count_trials(experiment_log)
    return Report(
        created_utc=datetime.now(UTC).isoformat(),
        identity=identity,
        periods=periods,
        main=main,
        grid=tuple(grid_rows),
        walk_forward=walk,
        windows=len(windows),
        distinct_runs=book.distinct_runs,
        trials_logged=logged,
        trials_distinct=distinct,
    )


def report_json(report: Report) -> str:
    def baseline(b: Baseline) -> dict[str, Any]:
        return {
            "name": b.name, "orders": b.orders, "seeds": b.seeds,
            "expectancy": b.expectancy.tolist(), "r_per_order": b.r_per_order.tolist(),
            "trades": b.trades.tolist(),
        }

    payload = {
        "created_utc": report.created_utc,
        "identity": report.identity,
        "distinct_runs": report.distinct_runs,
        "trials_logged": report.trials_logged,
        "trials_distinct": report.trials_distinct,
        "main": [
            {
                "params": m.params.describe(), "params_id": params_id(m.params),
                "funnel": m.funnel, "in_sample": asdict(m.in_sample),
                "by_sweep_type": {k: asdict(v) for k, v in m.by_sweep_type.items()},
                "by_side": {k: asdict(v) for k, v in m.by_side.items()},
                "excluded": asdict(m.excluded), "problem": asdict(m.problem),
                "orders": m.orders, "skipped_busy": m.skipped_busy,
                "real_r_per_order": m.real_r_per_order,
                "aligned": baseline(m.aligned), "unfiltered": baseline(m.unfiltered),
                "percentiles": {
                    "aligned_expectancy": percentile(m.in_sample.expectancy, m.aligned.expectancy),
                    "aligned_r_per_order": percentile(m.real_r_per_order, m.aligned.r_per_order),
                    "unfiltered_expectancy": percentile(
                        m.in_sample.expectancy, m.unfiltered.expectancy
                    ),
                    "unfiltered_r_per_order": percentile(
                        m.real_r_per_order, m.unfiltered.r_per_order
                    ),
                },
            }
            for m in report.main
        ],
        "grid": [
            {"params": p.describe(), "params_id": params_id(p), "orders": n, "in_sample": asdict(m)}
            for p, m, n in report.grid
        ],
        "walk_forward": [
            {
                "params_id": params_id(w.params), "tuned": asdict(w.tuned),
                "fixed": asdict(w.fixed), "chosen_params": w.chosen_params,
                "windows": [asdict(c) for c in w.result.windows],
            }
            for w in report.walk_forward
        ],
    }
    return json.dumps(payload, indent=2, default=encode_json_value, allow_nan=True)


def finite(value: float) -> bool:
    return bool(np.isfinite(value))

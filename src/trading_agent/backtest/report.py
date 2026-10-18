"""Deterministic report containing the full offline decision/fill/valuation trail."""

from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

import pandas as pd

from trading_agent.artifacts import encode_json_value, write_json_exclusive
from trading_agent.backtest.accounting import Costs
from trading_agent.backtest.baselines import baseline_suite
from trading_agent.backtest.engine import run_backtest
from trading_agent.backtest.metrics import evaluate
from trading_agent.governance import DatasetTier

_encode = encode_json_value  # Retained name for existing callers.


def compare_baselines(
    frame: pd.DataFrame, *, initial_cash: Decimal, costs: Costs, price_mode: str
) -> dict[str, object]:
    runs: list[dict[str, object]] = []
    for baseline in baseline_suite():
        result = run_backtest(
            frame,
            baseline,
            price_mode=price_mode,
            initial_cash=initial_cash,
            costs=costs,
            strategy_version=baseline.version,
        )
        runs.append(
            {
                "strategy": asdict(baseline),
                "metrics": asdict(evaluate(result)),
                "audit": asdict(result),
            }
        )
    return {
        "report_version": 1,
        "production_validation_eligible": False,
        "validation_tier": DatasetTier.RESEARCH_ONLY.value,
        "limitations": [
            "Synthetic adjusted units; no explicit dividends/splits or real-share accounting",
            "Retrospective adjustments and survivor-selected universe; not point-in-time proven",
            "Next observed open; unlimited liquidity; immediate sale-cash reuse",
            "Research assumptions only; no model promotion or execution authorization",
        ],
        "runs": runs,
    }


def write_report(report: dict[str, object], path: Path) -> None:
    """Refuse to overwrite an existing experiment. Caller owns artifact retention."""
    write_json_exclusive(report, path)

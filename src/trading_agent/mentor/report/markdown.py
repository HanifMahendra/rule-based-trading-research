"""Markdown rendering of the in-sample report (spec R-P6, R-RP6)."""

from __future__ import annotations

from typing import Any

import numpy as np

from trading_agent.mentor.backtest.runs import params_id
from trading_agent.mentor.report.build import MainResult, Report, label
from trading_agent.mentor.report.metrics import Metrics
from trading_agent.mentor.report.random_entry import Baseline, percentile


def _num(value: float | None, digits: int = 2) -> str:
    if value is None or not np.isfinite(value):
        return "-"
    return f"{value:.{digits}f}"


def _pct(value: float | None) -> str:
    if value is None or not np.isfinite(value):
        return "-"
    return f"{100 * value:.1f}%"


def _expectancy(m: Metrics) -> str:
    if m.trades == 0:
        return "-"
    return f"{m.expectancy:+.3f} [{m.ci_low:+.3f}, {m.ci_high:+.3f}]"


METRIC_HEADER = (
    "| Trades | Win rate | Expectancy R [95% CI] | Avg win R | Avg loss R | Profit factor "
    "| Max DD R | Break-even win rate | BE exits | Total R |"
)
METRIC_RULE = "|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|"


def _metric_cells(m: Metrics) -> str:
    return (
        f"| {m.trades} | {_pct(m.win_rate)} | {_expectancy(m)} | {_num(m.avg_win)} "
        f"| {_num(m.avg_loss)} | {_num(m.profit_factor)} | {_num(m.max_drawdown, 1)} "
        f"| {_pct(m.breakeven_win_rate)} | {m.breakevens} | {_num(m.total_r, 1)} |"
    )


def _spread(b: Baseline, values: np.ndarray[Any, np.dtype[np.float64]]) -> str:
    finite = values[np.isfinite(values)]
    if len(finite) == 0:
        return "-"
    p5, p50, p95 = np.percentile(finite, [5, 50, 95])
    return f"{p50:+.3f} [{p5:+.3f}, {p95:+.3f}]"


def _baseline_rows(m: MainResult) -> list[str]:
    rows = []
    for b in (m.aligned, m.unfiltered):
        rows.append(
            f"| {label(m.params)} | {b.name} | {_num(m.in_sample.expectancy, 3)} "
            f"| {_spread(b, b.expectancy)} "
            f"| {_num(percentile(m.in_sample.expectancy, b.expectancy), 1)} "
            f"| {_num(m.real_r_per_order, 3)} | {_spread(b, b.r_per_order)} "
            f"| {_num(percentile(m.real_r_per_order, b.r_per_order), 1)} "
            f"| {int(np.median(b.trades))} |"
        )
    return rows


def render(report: Report) -> str:
    periods = report.periods
    excluded = "; ".join(
        f"{e.start.date()} to {(e.end - np.timedelta64(1, 'D')).date()}" for e in periods.excluded
    )
    identity = report.identity
    lines = [
        "# XAUUSD mentor setup: in-sample report",
        "",
        f"Created {report.created_utc[:19]} UTC. Spec v0.8 (`docs/setup-spec.md`), data "
        "HistData.com XAUUSD M1 bid converted to 5M (`sia mentor-histdata`).",
        "",
        "> **This is not an edge-gate evaluation (`RULES.md` rule 17).** Nothing in this report "
        "is evidence of an edge. The holdout is closed: it was neither built nor simulated.",
        "",
        "## Scope",
        "",
        f"- In sample: {periods.evaluation_start.date()} to "
        f"{(periods.holdout_start - np.timedelta64(1, 'D')).date()}, without {excluded} "
        "(excluded: missing session hours). Holdout from "
        f"{periods.holdout_start.date()}: closed. Problem period from "
        f"{periods.problem_start.date()}: reported separately in section 5.",
        f"- Trials: **{report.trials_logged} mentor backtest runs are logged in total** "
        f"({report.trials_distinct} distinct parameter sets); this report ran "
        f"{report.distinct_runs} distinct parameter sets (48 mandatory, 4 x 81 walk-forward "
        "combinations, overlaps run once).",
        "- Holdout pre-registration (R-V8): only the four main configurations below, exactly "
        "(params ids " + ", ".join(f"`{params_id(m.params)}`" for m in report.main) + ").",
        f"- Data and code: {identity.get('data')}; slot bounds {identity.get('slot_bounds')}; "
        f"config {identity.get('config')}; code {identity.get('code')}.",
        "- Costs: spread 0.30 per trade (sensitivity 0.20 and 0.50 in section 3), commission 0, "
        "both placeholders (SQ-21). R multiples are after costs; 1R = entry minus stop at "
        "placement.",
        "- Expectancy intervals: 95% percentile bootstrap over trades (10,000 resamples), which "
        "assumes independent trades.",
        "",
        "## 1. Main result: fixed default configuration, no tuning",
        "",
        "`cancel_a` on, `cancel_c` off, spread 0.30, every other parameter at its spec default.",
        "",
        "| Configuration " + METRIC_HEADER,
        "|---" + METRIC_RULE,
    ]
    for m in report.main:
        lines.append(f"| {label(m.params)} " + _metric_cells(m.in_sample))
    lines += [
        "",
        "Orders and the one-position rule:",
        "",
        "| Configuration | Orders simulated | Skipped while busy | Exited trades |",
        "|---|---:|---:|---:|",
    ]
    for m in report.main:
        lines.append(
            f"| {label(m.params)} | {m.orders} | {m.skipped_busy} | {m.in_sample.trades} |"
        )
    lines += ["", "`ANY` split by sweep type, and every main configuration split by side:", "",
              "| Configuration | Split " + METRIC_HEADER, "|---|---" + METRIC_RULE]
    for m in report.main:
        if m.params.sweep_variant == "ANY":
            for key, value in sorted(m.by_sweep_type.items()):
                lines.append(f"| {label(m.params)} | {key} " + _metric_cells(value))
        for key, value in sorted(m.by_side.items()):
            lines.append(f"| {label(m.params)} | {key} " + _metric_cells(value))

    lines += [
        "",
        "## 2. Random-entry baselines (identical exit rules)",
        "",
        f"For each real order, {report.main[0].aligned.seeds if report.main else 0} seeds place a "
        "random order of the same side and geometry (entry offset from the close, stop, target and "
        "invalidation distances) at a random in-sample candle, simulated with the same lifecycle "
        "and costs. *Bias-aligned*: only candles where the 4H bias points in the order's "
        "direction. *No bias filter*: any candle, rule d switched off. The gap between the two "
        "isolates the 4H bias; the gap between the real setup and the bias-aligned baseline "
        "isolates the 5M trigger. Random orders are simulated independently.",
        "",
        "| Configuration | Baseline | Real expectancy R | Baseline median [p5, p95] "
        "| Real percentile "
        "| Real R per order | Baseline R per order median [p5, p95] | Real percentile "
        "| Median exited random trades |",
        "|---|---|---:|---|---:|---:|---|---:|---:|",
    ]
    for m in report.main:
        lines += _baseline_rows(m)

    lines += [
        "",
        "## 3. Mandatory grid (descriptive, 48 runs)",
        "",
        "Not a selection: the main result is fixed in advance. In sample.",
        "",
        "| Sweep | 1H context | cancel a | cancel c | Spread | Orders | Trades "
        "| Expectancy R [95% CI] | Profit factor | Max DD R |",
        "|---|---|---|---|---:|---:|---:|---|---:|---:|",
    ]
    for p, metrics, orders in report.grid:
        lines.append(
            f"| {p.sweep_variant} | {'on' if p.context_1h else 'off'} "
            f"| {'on' if p.cancel_a else 'off'} | {p.cancel_c} | {p.spread:.2f} | {orders} "
            f"| {metrics.trades} | {_expectancy(metrics)} | {_num(metrics.profit_factor)} "
            f"| {_num(metrics.max_drawdown, 1)} |"
        )

    lines += [
        "",
        "## 4. Walk-forward (secondary): does tuning add value?",
        "",
        f"{report.windows} windows inside the two clean in-sample blocks (6-month train, 2-month "
        "test, 2-month step). On each training window the combination of `timeout_n`, "
        "`shift_timeout`, `context_valid_h` and `min_rr` (81 combinations) with the highest "
        "expectancy among those with at least 20 trades is chosen and scored on the next test "
        "window. *Fixed* is the main configuration on exactly the same test windows.",
        "",
        "| Configuration | Variant " + METRIC_HEADER + " Windows without a choice |",
        "|---|---" + METRIC_RULE + "---:|",
    ]
    for w in report.walk_forward:
        empty = sum(1 for c in w.result.windows if c.chosen is None)
        lines.append(f"| {label(w.params)} | tuned " + _metric_cells(w.tuned) + f" {empty} |")
        lines.append(f"| {label(w.params)} | fixed " + _metric_cells(w.fixed) + " - |")
    lines += ["", "Chosen combinations per window:", "",
              "| Configuration | Test window | Chosen (timeout_n / shift_timeout / "
              "context_valid_h / min_rr) | Train trades | Train expectancy R | Test trades |",
              "|---|---|---|---:|---:|---:|"]
    for w in report.walk_forward:
        for c in w.result.windows:
            chosen = "none" if c.chosen is None else " / ".join(
                str(v) for v in w.chosen_params[c.chosen].values()
            )
            lines.append(
                f"| {label(w.params)} | {c.test_start.date()} to {c.test_end.date()} | {chosen} "
                f"| {c.train_trades} | {_num(c.train_expectancy, 3)} | {c.test_trades} |"
            )

    lines += [
        "",
        "## 5. Periods reported separately (not pooled)",
        "",
        "| Configuration | Period " + METRIC_HEADER,
        "|---|---" + METRIC_RULE,
    ]
    for m in report.main:
        excluded_cells = _metric_cells(m.excluded)
        lines.append(f"| {label(m.params)} | excluded 2023-02 to 2023-07 " + excluded_cells)
        lines.append(f"| {label(m.params)} | problem period " + _metric_cells(m.problem))

    lines += ["", "## 6. Setup funnel (in sample)", "",
              "| Configuration | Outcome | Setups |", "|---|---|---:|"]
    for m in report.main:
        for key, count in m.funnel.items():
            lines.append(f"| {label(m.params)} | `{key}` | {count} |")

    lines += [
        "",
        "## 7. Limitations",
        "",
        "- Bid prices only; the spread is a constant cost per trade, entries have no slippage, "
        "stop slippage is 0, and swap/financing is not modeled.",
        "- Data: HistData clock inferred from the data (spec R-D1b); February to July 2023 "
        "excluded; holiday early closes are unexpected gaps (no patterns across them).",
        "- Intrabar order is unknown on 5M candles; the conservative assumptions of spec R-K2, "
        "R-E3 and R-SM8 apply.",
        "- The bootstrap treats trades as independent; clustered trades make the intervals too "
        "narrow.",
        "- Multiple testing: see the trial count above. No Deflated Sharpe Ratio is computed "
        "(the edge-gate form for this setup, SQ-22, is open).",
        "- Baselines simulate random orders independently, without the one-position chain.",
        "- Yakitori's answers to YQ-1 to YQ-3 are pending; the defaults are in the spec.",
        "",
        "## 8. Reproduce",
        "",
        "```powershell",
        ".venv/Scripts/sia mentor-report data/xauusd_5m.csv --source-timezone UTC `",
        "    --slot-bounds data/xauusd_5m.uncertain.csv --config configs/mentor/xauusd.toml `",
        "    --output reports/<new file>.md",
        "```",
        "",
    ]
    return "\n".join(lines)

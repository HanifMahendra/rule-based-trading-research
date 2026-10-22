from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd
from structlog.stdlib import BoundLogger

from trading_agent.backtest.accounting import Costs
from trading_agent.backtest.comparison import compare_suite_v2
from trading_agent.backtest.report import compare_baselines, write_report
from trading_agent.config import get_settings
from trading_agent.governance import DataUse, require_data_use
from trading_agent.logging import configure_logging, get_logger
from trading_agent.market_data.cache import create_snapshot, read_cache
from trading_agent.market_data.calendars import CALENDAR_CHOICES, Timeframe, calendar_by_name
from trading_agent.market_data.models import AdjustmentStatus, NormalizedMarketData
from trading_agent.market_data.providers import StooqProvider, YahooChartProvider
from trading_agent.market_data.service import ingest_csv, ingest_from_provider


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sia")
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest = subparsers.add_parser("ingest", help="Download normalized daily market data")
    ingest.add_argument("--start", type=date.fromisoformat)
    ingest.add_argument("--end", type=date.fromisoformat, default=date.today())
    ingest.add_argument("--symbols", nargs="+")
    ingest.add_argument("--provider", choices=("yahoo", "stooq"), default="yahoo")
    ingest.add_argument("--calendar", choices=CALENDAR_CHOICES, default="xnys")

    local = subparsers.add_parser("ingest-csv", help="Normalize and cache a local CSV")
    local.add_argument("symbol")
    local.add_argument("path", type=Path)
    local.add_argument(
        "--adjustment-status", type=AdjustmentStatus, choices=list(AdjustmentStatus), required=True
    )
    local.add_argument("--calendar", choices=CALENDAR_CHOICES, default="xnys")
    backtest = subparsers.add_parser(
        "backtest", help="Compare offline synthetic research baselines"
    )
    backtest.add_argument("--cache-dir", type=Path, required=True)
    backtest.add_argument("--output", type=Path, required=True)
    backtest.add_argument("--price-mode", choices=["synthetic_adjusted"], required=True)
    backtest.add_argument("--initial-cash", type=Decimal, default=Decimal("100000"))
    backtest.add_argument("--commission-bps", type=Decimal, default=Decimal("1"))
    backtest.add_argument("--slippage-bps", type=Decimal, default=Decimal("5"))
    backtest.add_argument("--fixed-fee", type=Decimal, default=Decimal("0"))
    backtest.add_argument("--suite", choices=("v1", "v2"), default="v1")
    backtest.add_argument("--seeds", type=int, default=200, help="v2 random-entry seeds")
    backtest.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    backtest.add_argument("--hold-symbol", default="SPY", help="v2 single-asset hold benchmark")
    backtest.add_argument(
        "--experiment-log", type=Path, default=Path("artifacts/experiments/log.jsonl")
    )
    backtest.add_argument(
        "--no-audit", action="store_true", help="v2: omit full audits of the named candidates"
    )
    backtest.add_argument(
        "--random-entry-audit",
        action="store_true",
        help="v2: also keep full audits for every random-entry seed (very large; off by default)",
    )
    research = subparsers.add_parser("ml-research", help="Train the fixed research-only ML suite")
    research.add_argument("--cache-dir", type=Path, required=True)
    research.add_argument("--output-dir", type=Path, required=True)
    research.add_argument(
        "--use", type=DataUse, choices=list(DataUse), default=DataUse.RESEARCH_TRAINING
    )
    eligibility = subparsers.add_parser(
        "dataset-eligibility", help="Check a dataset use; fail closed"
    )
    eligibility.add_argument("--cache-dir", type=Path, required=True)
    eligibility.add_argument("--use", type=DataUse, choices=list(DataUse), required=True)

    mentor_load = subparsers.add_parser(
        "mentor-load", help="Validate a 5M CSV and summarize gaps and 1H/4H candles (JSON)"
    )
    _add_mentor_data_arguments(mentor_load)
    verify = subparsers.add_parser(
        "mentor-verify-htf", help="Compare resampled candles with chart OHLC values (JSON)"
    )
    _add_mentor_data_arguments(verify)
    verify.add_argument("reference", type=Path, help="CSV: timestamp, open, high, low, close")
    verify.add_argument("--reference-timezone", required=True, help="Chart display timezone")
    verify.add_argument("--reference-timestamp-format")
    verify.add_argument("--tolerance", type=float, required=True, help="Max abs price diff")
    verify.add_argument("--timeframe", choices=("1h", "4h"), default="4h")
    histdata = subparsers.add_parser(
        "mentor-histdata", help="Convert HistData.com M1 files to a validated UTC 5M CSV"
    )
    histdata.add_argument("sources", type=Path, nargs="+", help="HistData .zip or .csv files")
    histdata.add_argument("--output", type=Path, required=True, help="New 5M CSV path")
    histdata.add_argument("--calendar", choices=CALENDAR_CHOICES, default="metals")
    detect = subparsers.add_parser(
        "mentor-detect", help="Export the detector chain per sweep (CSV) for visual checks"
    )
    _add_mentor_data_arguments(detect)
    detect.add_argument("--slot-bounds", type=Path, help="<5M CSV>.uncertain.csv from HistData")
    detect.add_argument("--output", type=Path, required=True, help="New CSV path")
    backtest_mentor = subparsers.add_parser(
        "mentor-backtest", help="Run the mentor setup over a predeclared variant grid"
    )
    _add_mentor_data_arguments(backtest_mentor)
    backtest_mentor.add_argument("--slot-bounds", type=Path, help="<5M CSV>.uncertain.csv")
    backtest_mentor.add_argument("--config", type=Path, required=True, help="Periods and grids")
    backtest_mentor.add_argument("--grid", default=None, help="Grid name in the config")
    backtest_mentor.add_argument("--output-root", type=Path, default=Path("artifacts/mentor/runs"))
    backtest_mentor.add_argument(
        "--experiment-log", type=Path, default=Path("artifacts/experiments/log.jsonl")
    )
    backtest_mentor.add_argument(
        "--include-holdout",
        metavar="OWNER_APPROVAL",
        help="Owner's approval text; without it the holdout is never simulated",
    )
    report_cmd = subparsers.add_parser(
        "mentor-report", help="In-sample report (main result, grid, walk-forward, baselines)"
    )
    _add_mentor_data_arguments(report_cmd)
    report_cmd.add_argument("--slot-bounds", type=Path, help="<5M CSV>.uncertain.csv")
    report_cmd.add_argument("--config", type=Path, required=True)
    report_cmd.add_argument("--output", type=Path, required=True, help="New Markdown file")
    report_cmd.add_argument("--json-output", type=Path, help="New JSON file (default: artifacts)")
    report_cmd.add_argument("--output-root", type=Path, default=Path("artifacts/mentor/runs"))
    report_cmd.add_argument(
        "--experiment-log", type=Path, default=Path("artifacts/experiments/log.jsonl")
    )
    report_cmd.add_argument("--seeds", type=int, default=200, help="Random-entry seeds")
    samples = subparsers.add_parser(
        "mentor-samples", help="Seeded in-sample detector samples with charts for the mentor"
    )
    _add_mentor_data_arguments(samples)
    samples.add_argument("--detections", type=Path, required=True, help="mentor-detect CSV")
    samples.add_argument("--config", type=Path, required=True, help="Periods (holdout start)")
    samples.add_argument("--seed", type=int, required=True)
    samples.add_argument("--n", type=int, default=15, help="Number of samples")
    samples.add_argument("--start", type=pd.Timestamp, required=True, help="UTC, inclusive")
    samples.add_argument("--end", type=pd.Timestamp, required=True, help="UTC, exclusive")
    samples.add_argument("--side", choices=("long", "short"))
    samples.add_argument("--sweep-type", choices=("TS", "TBS"))
    samples.add_argument("--aligned", action=argparse.BooleanOptionalAction, default=None,
                         help="4H bias in the setup's direction")
    samples.add_argument("--context-1h", action=argparse.BooleanOptionalAction, default=None)
    samples.add_argument("--reached-cisd", action="store_true",
                         help="Only sweeps whose shift was found and CISD confirmed")
    samples.add_argument("--recall-week", type=Path,
                         help="Directory from mentor-recall-week, named in the template")
    samples.add_argument("--output-dir", type=Path, required=True, help="New directory")
    recall = subparsers.add_parser(
        "mentor-recall-week", help="Seeded complete in-sample week as plain charts for recall"
    )
    _add_mentor_data_arguments(recall)
    recall.add_argument("--config", type=Path, required=True, help="Periods (holdout start)")
    recall.add_argument("--seed", type=int, required=True)
    recall.add_argument("--start", type=pd.Timestamp, required=True, help="UTC, inclusive")
    recall.add_argument("--end", type=pd.Timestamp, required=True, help="UTC, exclusive")
    recall.add_argument("--avoid", type=Path, nargs="*", default=[],
                        help="samples.csv files whose weeks are skipped")
    recall.add_argument("--output-dir", type=Path, required=True, help="New directory")
    evaluate = subparsers.add_parser(
        "mentor-evaluate", help="Precision, recall and CISD/Shift order from the mentor's forms"
    )
    evaluate.add_argument("--review", nargs=2, action="append", default=[], type=Path,
                          metavar=("SET_DIR", "FORM"), help="Sample set and its filled form")
    evaluate.add_argument("--recall", nargs=2, type=Path, metavar=("WEEK_DIR", "FORM"),
                          help="Recall week and its filled form")
    evaluate.add_argument("--detections", type=Path,
                          help="Full mentor-detect export covering the recall week")
    evaluate.add_argument("--config", type=Path, required=True, help="Periods (holdout start)")
    evaluate.add_argument("--output-dir", type=Path, required=True, help="New directory")
    prereg = subparsers.add_parser(
        "mentor-preregister", help="Log the pre-registered holdout configurations as a record"
    )
    prereg.add_argument("--config", type=Path, required=True)
    prereg.add_argument(
        "--experiment-log", type=Path, default=Path("artifacts/experiments/log.jsonl")
    )
    return parser


def _add_mentor_data_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("path", type=Path, help="5M CSV: timestamp, OHLC, volume")
    command.add_argument("--source-timezone", required=True, help="Timezone of naive timestamps")
    command.add_argument("--timestamp-format", help="strptime format; ISO 8601 by default")
    command.add_argument("--calendar", choices=CALENDAR_CHOICES, default="metals")
    command.add_argument("--grid-anchor", type=time.fromisoformat, default=time(17, 0))
    command.add_argument("--grid-timezone", default="America/New_York")


def main() -> None:
    args = build_parser().parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    logger = get_logger(component="cli")

    if args.command in ("ml-research", "dataset-eligibility"):
        from trading_agent.ml.data import development_folds, load_examples

        examples = load_examples(args.cache_dir)
        require_data_use(examples.evidence, args.use)
        if args.command == "dataset-eligibility":
            logger.info(
                "dataset_use_allowed",
                use=args.use.value,
                validation_tier=examples.evidence.validation_tier.value,
            )
            return
        from trading_agent.ml.experiment import run_experiment

        report = run_experiment(examples, development_folds(), args.output_dir, use=args.use)
        logger.info(
            "research_ml_completed",
            status=report["status"],
            output=str(args.output_dir),
            validation_tier="RESEARCH_ONLY",
            production_validation_eligible=False,
        )
        if report["status"] != "SUCCEEDED":
            raise SystemExit(1)
    elif args.command == "backtest":
        if args.output.exists():
            raise FileExistsError("Choose a new report path; existing experiments are preserved")
        paths = sorted(args.cache_dir.glob("*.csv.gz"))
        if not paths:
            raise ValueError("No checksummed cache files in the requested directory")
        frame = pd.concat([read_cache(path) for path in paths], ignore_index=True)
        costs = Costs(args.commission_bps, args.slippage_bps, args.fixed_fee)
        if args.suite == "v1":
            report = compare_baselines(
                frame, initial_cash=args.initial_cash, costs=costs, price_mode=args.price_mode
            )
        else:
            report = compare_suite_v2(
                frame,
                initial_cash=args.initial_cash,
                costs=costs,
                price_mode=args.price_mode,
                seeds=args.seeds,
                hold_symbol=args.hold_symbol,
                workers=args.workers,
                include_audit=not args.no_audit,
                random_entry_audit=args.random_entry_audit,
                experiment_log=args.experiment_log,
                progress=lambda step: logger.info("research_backtest_progress", step=step),
            )
        write_report(report, args.output)
        logger.info(
            "research_backtest_completed",
            output=str(args.output),
            suite=args.suite,
            production_validation_eligible=False,
            strategies=len(report["runs"]),  # type: ignore[arg-type]
        )
    elif args.command == "ingest":
        provider = YahooChartProvider() if args.provider == "yahoo" else StooqProvider()
        start = args.start or settings.market_data_start
        symbols = args.symbols or list(settings.market_data_universe)
        calendar = calendar_by_name(args.calendar)
        now = datetime.now(UTC)
        snapshot = create_snapshot(settings.data_dir, provider.name, now)
        for symbol in symbols:
            result = ingest_from_provider(
                provider, symbol, start, args.end, snapshot, calendar=calendar, now=now
            )
            _log_ingested(logger, result, snapshot)
    elif args.command in (
        "mentor-load", "mentor-verify-htf", "mentor-detect", "mentor-backtest", "mentor-report"
    ):
        _run_mentor_data_command(args)
    elif args.command == "mentor-samples":
        _run_mentor_samples(args)
    elif args.command == "mentor-recall-week":
        _run_mentor_recall_week(args)
    elif args.command == "mentor-evaluate":
        _run_mentor_evaluate(args)
    elif args.command == "mentor-preregister":
        from trading_agent.backtest.comparison import append_experiment_log
        from trading_agent.mentor.backtest.runs import preregistration_record
        from trading_agent.mentor.periods import load_preregistered

        record = preregistration_record(args.config, load_preregistered(args.config))
        append_experiment_log(args.experiment_log, [record])
        print(json.dumps(record, indent=2))
    elif args.command == "mentor-histdata":
        from trading_agent.mentor.data.histdata import convert_histdata

        conversion = convert_histdata(args.sources, args.output, calendar_by_name(args.calendar))
        summary = {
            "output": str(conversion.output),
            "m1_rows_read": conversion.m1_report.rows_read,
            "m1_rows_loaded": conversion.m1_report.rows_loaded,
            "m1_closed_session_flat_bars_dropped": (
                conversion.m1_report.closed_session_flat_bars_dropped
            ),
            "m1_unexpected_gaps": len(conversion.m1_report.unexpected_gaps),
            "m1_conflicting_minutes_dropped": len(conversion.conflicting_minutes),
            "m1_rows_reordered": conversion.reordered_rows,
            "excluded_5m_slots": len(conversion.excluded_5m_slots),
            "bars_5m": conversion.bars_5m,
            "partial_5m_bars": conversion.partial_5m_bars,
        }
        print(json.dumps(summary, indent=2))
    elif args.command == "ingest-csv":
        now = datetime.now(UTC)
        snapshot = create_snapshot(settings.data_dir, "local_csv", now)
        result = ingest_csv(
            args.path,
            args.symbol,
            snapshot,
            args.adjustment_status,
            calendar=calendar_by_name(args.calendar),
            now=now,
        )
        _log_ingested(logger, result, snapshot)


def _run_mentor_data_command(args: argparse.Namespace) -> None:
    _check_holdout_request(args)
    from trading_agent.mentor.data import SessionGrid, compare_with_reference, load_5m_csv, resample
    from trading_agent.mentor.data.summary import comparison_summary, load_summary

    bars = load_5m_csv(
        args.path,
        source_timezone=args.source_timezone,
        calendar=calendar_by_name(args.calendar),
        timestamp_format=args.timestamp_format,
    )
    grid = SessionGrid(anchor=args.grid_anchor, timezone=args.grid_timezone)
    if args.command == "mentor-detect":
        from trading_agent.mentor.data.histdata import read_slot_bounds
        from trading_agent.mentor.detectors import candles_from_bars, candles_from_htf
        from trading_agent.mentor.detectors.export import DetectorParams, detection_report

        bounds = read_slot_bounds(args.slot_bounds) if args.slot_bounds else None
        report = detection_report(
            candles_from_bars(bars, bounds),
            candles_from_htf(resample(bars, Timeframe.H4, grid=grid)),
            candles_from_htf(resample(bars, Timeframe.H1, grid=grid)),
            DetectorParams(grid=grid),
        )
        with args.output.open("x", encoding="utf-8", newline="") as handle:
            report.to_csv(handle, index=False)
        by_type = (report["side"] + "/" + report["sweep_type"]).value_counts().sort_index()
        summary = {
            "output": str(args.output),
            "sweeps": len(report),
            "by_side_and_type": {str(key): int(n) for key, n in by_type.items()},
            "aligned_with_bias": int(report["aligned"].astype(bool).sum()),
        }
        print(json.dumps(summary, indent=2))
        return
    if args.command == "mentor-backtest":
        _run_mentor_backtest(args, bars, grid)
        return
    if args.command == "mentor-report":
        _run_mentor_report(args, bars, grid)
        return
    if args.command == "mentor-load":
        candles = tuple(resample(bars, tf, grid=grid) for tf in (Timeframe.H1, Timeframe.H4))
        print(json.dumps(load_summary(bars, candles), indent=2))
        return
    comparison = compare_with_reference(
        resample(bars, Timeframe(args.timeframe), grid=grid),
        pd.read_csv(args.reference, dtype=str, keep_default_na=False),
        reference_timezone=args.reference_timezone,
        tolerance=args.tolerance,
        timestamp_format=args.reference_timestamp_format,
    )
    print(json.dumps(comparison_summary(comparison), indent=2))
    if not comparison.all_within_tolerance:
        raise SystemExit(1)


def _utc_timestamp(value: pd.Timestamp) -> pd.Timestamp:
    return value.tz_localize("UTC") if value.tzinfo is None else value.tz_convert("UTC")


def _pre_holdout_bars(args: argparse.Namespace, periods: Any) -> pd.DataFrame:
    """Validated 5M bars before the holdout; holdout rows are dropped before validation."""
    from trading_agent.mentor.data.loader import validate_5m_frame
    from trading_agent.mentor.review import pre_holdout, pre_holdout_raw

    raw = pre_holdout_raw(pd.read_csv(args.path, dtype=str, keep_default_na=False), periods)
    validated = validate_5m_frame(
        raw,
        source_timezone=args.source_timezone,
        calendar=calendar_by_name(args.calendar),
        timestamp_format=args.timestamp_format,
        source=str(args.path),
    )
    return pre_holdout(validated.frame, periods)


def _run_mentor_recall_week(args: argparse.Namespace) -> None:
    """One complete in-sample week, drawn with a seed, as plain charts and a recall form."""
    from trading_agent.mentor.backtest.runs import file_sha256
    from trading_agent.mentor.periods import load_periods
    from trading_agent.mentor.review import complete_weeks, pick_recall_week, write_recall_week

    periods = load_periods(args.config)
    start, end = _utc_timestamp(args.start), _utc_timestamp(args.end)
    if end > periods.holdout_start:
        raise PermissionError(f"Recall range ends {end} after the holdout start")
    avoid = [
        pd.Timestamp(t).tz_convert("UTC")
        for path in args.avoid
        for t in pd.read_csv(path)["penetration_utc"]
    ]
    bars = _pre_holdout_bars(args, periods)
    weeks = complete_weeks(bars, calendar_by_name(args.calendar), periods, start=start, end=end,
                           avoid=avoid)
    week = pick_recall_week(weeks, args.seed)
    identity = {
        "bars": {str(args.path): file_sha256(args.path)},
        "config": {str(args.config): file_sha256(args.config)},
        "avoided": {str(path): file_sha256(path) for path in args.avoid},
        "range": {"start": start.isoformat(), "end": end.isoformat()},
    }
    directory = write_recall_week(week, bars, args.output_dir, identity)
    print(json.dumps({"output": str(directory), **week.describe()}, indent=2))


def _run_mentor_evaluate(args: argparse.Namespace) -> None:
    """Counts and proportions from the mentor's filled forms (format mentor-evaluation/1)."""
    from trading_agent.mentor.backtest.runs import file_sha256
    from trading_agent.mentor.evaluate import (
        FORMAT,
        evaluate_recall,
        evaluate_review,
        write_evaluation,
    )
    from trading_agent.mentor.periods import load_periods

    if not args.review and not args.recall:
        raise SystemExit("Give --review and/or --recall")
    if args.recall and not args.detections:
        raise SystemExit("--recall needs --detections")
    periods = load_periods(args.config)
    forms = [form for _, form in args.review] + ([args.recall[1]] if args.recall else [])
    report = {
        "format": FORMAT,
        "inputs": {
            "forms": {str(form): file_sha256(form) for form in forms},
            "detections": {str(args.detections): file_sha256(args.detections)}
            if args.detections else None,
            "config": {str(args.config): file_sha256(args.config)},
        },
        "precision": [
            evaluate_review(set_dir, form.read_text(encoding="utf-8"))
            for set_dir, form in args.review
        ],
        "recall": evaluate_recall(
            args.recall[0], args.recall[1].read_text(encoding="utf-8"),
            pd.read_csv(args.detections), periods,
        ) if args.recall else None,
    }
    directory = write_evaluation(report, args.output_dir)
    print(json.dumps({"output": str(directory), "format": FORMAT}, indent=2))


def _run_mentor_samples(args: argparse.Namespace) -> None:
    """Samples for the mentor: in sample only; bars are cut at the holdout before loading."""
    from trading_agent.mentor.backtest.runs import file_sha256
    from trading_agent.mentor.periods import load_periods
    from trading_agent.mentor.review import (
        SampleFilter,
        load_recall_week,
        select_samples,
        write_review_set,
    )

    periods = load_periods(args.config)
    selection = select_samples(
        pd.read_csv(args.detections),
        periods,
        seed=args.seed,
        n=args.n,
        start=_utc_timestamp(args.start),
        end=_utc_timestamp(args.end),
        filters=SampleFilter(args.side, args.sweep_type, args.aligned, args.context_1h,
                             args.reached_cisd),
    )
    recall = load_recall_week(args.recall_week) if args.recall_week else None
    bars = _pre_holdout_bars(args, periods)
    identity = {
        "detections": {str(args.detections): file_sha256(args.detections)},
        "bars": {str(args.path): file_sha256(args.path)},
        "config": {str(args.config): file_sha256(args.config)},
    }
    directory = write_review_set(selection, bars, args.output_dir, identity,
                                 str(args.detections), recall=recall)
    print(json.dumps({"output": str(directory), "samples": len(selection.rows),
                      "pool": selection.pool, "seed": selection.seed}, indent=2))


def _check_holdout_request(args: argparse.Namespace) -> None:
    """Before any data is read: a holdout run must use pre-registered parameters only (R-V8)."""
    if args.command != "mentor-backtest" or not args.include_holdout:
        return
    from trading_agent.mentor.backtest.runs import load_grid, require_preregistered
    from trading_agent.mentor.data import SessionGrid
    from trading_agent.mentor.periods import load_preregistered
    from trading_agent.mentor.strategy.params import SetupParams

    base = SetupParams(grid=SessionGrid(anchor=args.grid_anchor, timezone=args.grid_timezone))
    variants = load_grid(args.config, args.grid, base) if args.grid else (base,)
    preregistered = load_preregistered(args.config, base)
    for params in variants:
        require_preregistered(params, preregistered)


def _run_mentor_backtest(args: argparse.Namespace, bars: Any, grid: Any) -> None:
    from trading_agent.mentor.backtest.engine import run_backtest
    from trading_agent.mentor.backtest.runs import (
        MarketCache,
        code_version,
        counts,
        file_sha256,
        load_grid,
        write_run,
    )
    from trading_agent.mentor.data import resample
    from trading_agent.mentor.data.histdata import read_slot_bounds
    from trading_agent.mentor.detectors import candles_from_bars, candles_from_htf
    from trading_agent.mentor.periods import load_periods
    from trading_agent.mentor.strategy.params import SetupParams

    periods = load_periods(args.config)
    base = SetupParams(grid=grid)
    variants = load_grid(args.config, args.grid, base) if args.grid else (base,)
    bounds = read_slot_bounds(args.slot_bounds) if args.slot_bounds else None
    cache = MarketCache(
        candles_from_bars(bars, bounds),
        candles_from_htf(resample(bars, Timeframe.H4, grid=grid)),
        candles_from_htf(resample(bars, Timeframe.H1, grid=grid)),
    )
    identity = {
        "data": {str(args.path): file_sha256(args.path)},
        "slot_bounds": {str(args.slot_bounds): file_sha256(args.slot_bounds)}
        if args.slot_bounds
        else None,
        "config": {str(args.config): file_sha256(args.config)},
        "code": code_version(Path.cwd()),
        "grid": args.grid,
    }
    written = []
    for params in variants:
        result = run_backtest(
            cache.get(params), params, periods, holdout_approval=args.include_holdout
        )
        directory = write_run(
            result, args.output_root, identity, args.experiment_log, args.include_holdout
        )
        written.append({"output": str(directory), "counts": counts(result)})
    print(json.dumps({"runs": len(written), "holdout_included": bool(args.include_holdout),
                      "first": written[0] if written else None}, indent=2))


def _run_mentor_report(args: argparse.Namespace, bars: Any, grid: Any) -> None:
    import sys

    from trading_agent.mentor.backtest.runs import MarketCache, code_version, file_sha256
    from trading_agent.mentor.data import resample
    from trading_agent.mentor.data.histdata import read_slot_bounds
    from trading_agent.mentor.detectors import candles_from_bars, candles_from_htf
    from trading_agent.mentor.periods import load_periods
    from trading_agent.mentor.report.build import build_report, report_json
    from trading_agent.mentor.report.markdown import render
    from trading_agent.mentor.strategy.params import SetupParams

    json_output = args.json_output or Path("artifacts/mentor/reports") / (
        args.output.stem + ".json"
    )
    for target in (args.output, json_output):
        if target.exists():
            raise FileExistsError(f"{target} exists; reports are never overwritten")
    bounds = read_slot_bounds(args.slot_bounds) if args.slot_bounds else None
    cache = MarketCache(
        candles_from_bars(bars, bounds),
        candles_from_htf(resample(bars, Timeframe.H4, grid=grid)),
        candles_from_htf(resample(bars, Timeframe.H1, grid=grid)),
    )
    identity = {
        "data": {str(args.path): file_sha256(args.path)},
        "slot_bounds": {str(args.slot_bounds): file_sha256(args.slot_bounds)}
        if args.slot_bounds
        else None,
        "config": {str(args.config): file_sha256(args.config)},
        "code": code_version(Path.cwd()),
    }
    report = build_report(
        cache,
        load_periods(args.config),
        args.config,
        identity,
        args.output_root,
        args.experiment_log,
        base=SetupParams(grid=grid),
        seeds=args.seeds,
        progress=lambda message: print(message, file=sys.stderr, flush=True),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    json_output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(render(report))
    with json_output.open("x", encoding="utf-8") as handle:
        handle.write(report_json(report))
    print(json.dumps({"report": str(args.output), "json": str(json_output),
                      "distinct_runs": report.distinct_runs,
                      "trials_logged": report.trials_logged}, indent=2))


def _log_ingested(logger: BoundLogger, result: NormalizedMarketData, snapshot: Path) -> None:
    logger.info(
        "market_data_ingested",
        snapshot=str(snapshot),
        symbol=result.report.symbol,
        rows=result.report.output_rows,
        gaps=len(result.report.missing_weekdays),
        adjustment_status=result.report.adjustment_status.value,
        unclosed_bars_dropped=[ts.isoformat() for ts in result.dropped_unclosed],
    )


if __name__ == "__main__":
    main()

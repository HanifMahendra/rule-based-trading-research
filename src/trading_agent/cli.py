from __future__ import annotations

import argparse
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd
from structlog.stdlib import BoundLogger

from trading_agent.backtest.accounting import Costs
from trading_agent.backtest.comparison import compare_suite_v2
from trading_agent.backtest.report import compare_baselines, write_report
from trading_agent.config import get_settings
from trading_agent.governance import DataUse, require_data_use
from trading_agent.logging import configure_logging, get_logger
from trading_agent.market_data.cache import create_snapshot, read_cache
from trading_agent.market_data.calendars import CALENDAR_CHOICES, calendar_by_name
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
    return parser


def main() -> None:
    args = build_parser().parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    logger = get_logger(component="market_data_cli")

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

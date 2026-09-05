from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from trading_agent.config import get_settings
from trading_agent.logging import configure_logging, get_logger
from trading_agent.market_data.models import AdjustmentStatus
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

    local = subparsers.add_parser("ingest-csv", help="Normalize and cache a local CSV")
    local.add_argument("symbol")
    local.add_argument("path", type=Path)
    local.add_argument(
        "--adjustment-status", type=AdjustmentStatus, choices=list(AdjustmentStatus), required=True
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    logger = get_logger(component="market_data_cli")

    if args.command == "ingest":
        provider = YahooChartProvider() if args.provider == "yahoo" else StooqProvider()
        start = args.start or settings.market_data_start
        symbols = args.symbols or list(settings.market_data_universe)
        for symbol in symbols:
            result = ingest_from_provider(provider, symbol, start, args.end, settings.data_dir)
            logger.info(
                "market_data_ingested",
                symbol=result.report.symbol,
                rows=result.report.output_rows,
                gaps=len(result.report.missing_weekdays),
                adjustment_status=result.report.adjustment_status.value,
            )
    elif args.command == "ingest-csv":
        result = ingest_csv(args.path, args.symbol, settings.data_dir, args.adjustment_status)
        logger.info(
            "market_data_ingested",
            symbol=result.report.symbol,
            rows=result.report.output_rows,
            gaps=len(result.report.missing_weekdays),
            adjustment_status=result.report.adjustment_status.value,
        )


if __name__ == "__main__":
    main()

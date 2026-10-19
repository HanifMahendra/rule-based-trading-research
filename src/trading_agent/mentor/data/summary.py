"""JSON-ready summaries of a load and of a reference comparison, with UTC and WIB times."""

from __future__ import annotations

from typing import Any

import pandas as pd

from trading_agent.mentor.data.loader import Bars5m, Gap
from trading_agent.mentor.data.resample import HtfBars, ReferenceComparison
from trading_agent.mentor.data.sessions import WIB

MAX_LISTED = 50


def _times(prefix: str, instant: pd.Timestamp) -> dict[str, str]:
    return {
        f"{prefix}_utc": instant.isoformat(),
        f"{prefix}_wib": instant.tz_convert(WIB).isoformat(),
    }


def _gap(gap: Gap) -> dict[str, Any]:
    return {
        **_times("start", gap.start),
        **_times("end", gap.end),
        "missing_bars": gap.missing_bars,
        "missing_open_bars": gap.missing_open_bars,
    }


def load_summary(bars: Bars5m, candles: tuple[HtfBars, ...]) -> dict[str, Any]:
    report = bars.report
    unexpected = report.unexpected_gaps
    return {
        "source": report.source,
        "source_timezone": report.source_timezone,
        "calendar": report.calendar,
        "rows_read": report.rows_read,
        "rows_loaded": report.rows_loaded,
        **_times("first_open", report.first_open),
        **_times("last_open", report.last_open),
        "ignored_columns": list(report.ignored_columns),
        "exact_duplicates_removed": len(report.exact_duplicates_removed),
        "closed_session_bars_dropped": len(report.closed_session_bars_dropped),
        "closed_session_bars_dropped_first": [
            ts.isoformat() for ts in report.closed_session_bars_dropped[:MAX_LISTED]
        ],
        "flat_zero_volume_bars": report.flat_zero_volume_bars,
        "gaps_expected": len(report.gaps) - len(unexpected),
        "gaps_unexpected": len(unexpected),
        "unexpected_gaps": [_gap(gap) for gap in unexpected[:MAX_LISTED]],
        "unexpected_gaps_not_listed": max(0, len(unexpected) - MAX_LISTED),
        "candles": {
            htf.timeframe.value: {
                "grid_anchor": htf.grid.anchor.strftime("%H:%M"),
                "grid_timezone": htf.grid.timezone,
                "total": len(htf.frame),
                "incomplete": int((~htf.frame["complete"]).sum()),
                "missing_buckets": len(htf.missing_buckets),
            }
            for htf in candles
        },
    }


def comparison_summary(comparison: ReferenceComparison) -> dict[str, Any]:
    return {
        "timeframe": comparison.timeframe.value,
        "tolerance": comparison.tolerance,
        "all_within_tolerance": comparison.all_within_tolerance,
        "candles": [
            {
                **_times("open_time", row.open_time),
                "found": row.found,
                "complete": row.complete,
                "reference_ohlc": list(row.reference),
                "resampled_ohlc": None if row.resampled is None else list(row.resampled),
                "max_abs_diff": row.max_abs_diff,
                "within_tolerance": row.within_tolerance,
            }
            for row in comparison.rows
        ],
    }

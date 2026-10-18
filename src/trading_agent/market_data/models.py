from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import pandas as pd


class AdjustmentStatus(StrEnum):
    RAW = "raw"
    ADJUSTED = "adjusted"
    PROVIDER_ADJUSTED_UNVERIFIED = "provider_adjusted_unverified"


@dataclass(frozen=True)
class ValidationReport:
    symbol: str
    source: str
    input_rows: int
    output_rows: int
    exact_duplicates_removed: int
    missing_weekdays: tuple[pd.Timestamp, ...]
    adjustment_status: AdjustmentStatus


@dataclass(frozen=True)
class NormalizedMarketData:
    frame: pd.DataFrame
    report: ValidationReport
    # Labels removed by the closed-candle guard because their close had not passed yet.
    dropped_unclosed: tuple[pd.Timestamp, ...] = ()

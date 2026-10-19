"""Frozen evaluation periods (spec R-V3, R-V3a, R-V3b, R-V6).

The boundaries live in a tracked TOML file (``configs/mentor/<instrument>.toml``). Loading
fails if the holdout boundary no longer equals the last ``holdout_fraction`` of the evaluation
range by time (floored to a UTC day), so the boundary cannot drift silently.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

import pandas as pd

Period = Literal["outside", "in_sample", "holdout", "problem"]


def _utc(value: str) -> pd.Timestamp:
    instant = pd.Timestamp(value)
    if instant.tzinfo is None:
        raise ValueError(f"Period times must carry a UTC offset: {value!r}")
    return instant.tz_convert("UTC")


@dataclass(frozen=True)
class DegradedRange:
    start: pd.Timestamp
    end: pd.Timestamp
    reason: str


@dataclass(frozen=True)
class EvaluationPeriods:
    evaluation_start: pd.Timestamp
    evaluation_end: pd.Timestamp
    holdout_fraction: float
    holdout_start: pd.Timestamp
    problem_start: pd.Timestamp
    frozen_on: date
    degraded: tuple[DegradedRange, ...] = ()

    def __post_init__(self) -> None:
        if not self.evaluation_start < self.holdout_start < self.evaluation_end:
            raise ValueError("Periods must satisfy evaluation_start < holdout_start < end")
        if self.problem_start < self.evaluation_end:
            raise ValueError("The problem period cannot overlap the evaluation range")
        if not 0 < self.holdout_fraction < 1:
            raise ValueError("holdout_fraction must be between 0 and 1")
        span = self.evaluation_end - self.evaluation_start
        expected = (self.evaluation_end - span * self.holdout_fraction).floor("D")
        if self.holdout_start != expected:
            raise ValueError(
                f"Holdout boundary {self.holdout_start} differs from the frozen rule ({expected})"
            )

    def classify(self, instant: pd.Timestamp) -> Period:
        """The period of an instant (for a setup: its order placement time)."""
        if instant < self.evaluation_start:
            return "outside"
        if instant >= self.problem_start:
            return "problem"
        if instant >= self.evaluation_end:
            return "outside"
        return "holdout" if instant >= self.holdout_start else "in_sample"

    def degraded_reason(self, instant: pd.Timestamp) -> str | None:
        for item in self.degraded:
            if item.start <= instant < item.end:
                return item.reason
        return None


def load_periods(path: Path) -> EvaluationPeriods:
    with path.open("rb") as handle:
        config: dict[str, Any] = tomllib.load(handle)
    periods = config["periods"]
    return EvaluationPeriods(
        evaluation_start=_utc(periods["evaluation_start"]),
        evaluation_end=_utc(periods["evaluation_end"]),
        holdout_fraction=float(periods["holdout_fraction"]),
        holdout_start=_utc(periods["holdout_start"]),
        problem_start=_utc(periods["problem_start"]),
        frozen_on=date.fromisoformat(periods["frozen_on"]),
        degraded=tuple(
            DegradedRange(_utc(item["start"]), _utc(item["end"]), str(item["reason"]))
            for item in config.get("degraded", [])
        ),
    )

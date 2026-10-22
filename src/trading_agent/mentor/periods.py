"""Frozen evaluation periods and walk-forward windows (spec R-V3, R-V3a, R-V3b, R-V6, R-V7).

The boundaries live in a tracked TOML file (``configs/mentor/<instrument>.toml``). Loading
fails if the holdout boundary no longer equals the last ``holdout_fraction`` of the evaluation
range by time (floored to a UTC day), so the boundary cannot drift silently.

Excluded ranges (owner decision) leave the evaluation like the problem period: setups placed in
them are reported separately, and walk-forward windows never span them; each clean block of the
in-sample range gets its own windows.

The same file pre-registers the only parameter sets a holdout run may evaluate (R-V8); they are
loaded with the periods so the engine checks them wherever it is called from.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from trading_agent.mentor.strategy.params import SetupParams

Period = Literal["outside", "in_sample", "excluded", "holdout", "problem"]


def _utc(value: str) -> pd.Timestamp:
    instant = pd.Timestamp(value)
    if instant.tzinfo is None:
        raise ValueError(f"Period times must carry a UTC offset: {value!r}")
    return instant.tz_convert("UTC")


@dataclass(frozen=True)
class ExcludedRange:
    start: pd.Timestamp
    end: pd.Timestamp
    reason: str


@dataclass(frozen=True)
class Window:
    """One walk-forward step: train on ``[train_start, test_start)``, test on
    ``[test_start, test_end)``."""

    block: int
    train_start: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp


@dataclass(frozen=True)
class EvaluationPeriods:
    evaluation_start: pd.Timestamp
    evaluation_end: pd.Timestamp
    holdout_fraction: float
    holdout_start: pd.Timestamp
    problem_start: pd.Timestamp
    frozen_on: date
    excluded: tuple[ExcludedRange, ...] = ()
    holdout_registered: tuple[SetupParams, ...] = ()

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
        for item in self.excluded:
            if not self.evaluation_start <= item.start < item.end <= self.holdout_start:
                raise ValueError("Excluded ranges must lie inside the in-sample range")

    def classify(self, instant: pd.Timestamp) -> Period:
        """The period of an instant (for a setup: its order placement time)."""
        if instant < self.evaluation_start:
            return "outside"
        if instant >= self.problem_start:
            return "problem"
        if instant >= self.evaluation_end:
            return "outside"
        if instant >= self.holdout_start:
            return "holdout"
        if any(item.start <= instant < item.end for item in self.excluded):
            return "excluded"
        return "in_sample"

    def in_sample_blocks(self) -> tuple[tuple[pd.Timestamp, pd.Timestamp], ...]:
        """Contiguous in-sample ranges between the excluded ranges."""
        blocks = []
        start = self.evaluation_start
        for item in sorted(self.excluded, key=lambda e: e.start):
            if item.start > start:
                blocks.append((start, item.start))
            start = max(start, item.end)
        if start < self.holdout_start:
            blocks.append((start, self.holdout_start))
        return tuple(blocks)

    def walk_forward_windows(
        self, train_months: int = 6, test_months: int = 2
    ) -> tuple[Window, ...]:
        """Rolling windows inside each clean block; only complete windows (R-V7).

        Steps by ``test_months``. A window never spans an excluded range, and the data on both
        sides of one is never joined into a single series.
        """
        if train_months < 1 or test_months < 1:
            raise ValueError("Window lengths must be at least one month")
        windows = []
        for number, (block_start, block_end) in enumerate(self.in_sample_blocks()):
            train_start = block_start
            while True:
                test_start = train_start + pd.DateOffset(months=train_months)
                test_end = test_start + pd.DateOffset(months=test_months)
                if test_end > block_end:
                    break
                windows.append(Window(number, train_start, test_start, test_end))
                train_start = train_start + pd.DateOffset(months=test_months)
        return tuple(windows)


def load_preregistered(config: Path, base: SetupParams | None = None) -> tuple[SetupParams, ...]:
    """The holdout configurations pre-registered in ``[holdout_preregistration]`` (R-V8)."""
    with config.open("rb") as handle:
        section: dict[str, Any] = tomllib.load(handle).get("holdout_preregistration", {})
    if not section:
        return ()
    base = replace(base or SetupParams(), **section.get("common", {}))
    return tuple(replace(base, **item) for item in section["configs"])


def load_periods(path: Path) -> EvaluationPeriods:
    """Frozen periods and the holdout pre-registration (at the default ``SetupParams``)."""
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
        excluded=tuple(
            ExcludedRange(_utc(item["start"]), _utc(item["end"]), str(item["reason"]))
            for item in config.get("excluded", [])
        ),
        holdout_registered=load_preregistered(path),
    )

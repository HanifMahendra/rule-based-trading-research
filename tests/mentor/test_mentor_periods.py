from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from trading_agent.mentor.periods import load_periods

CONFIG = Path(__file__).resolve().parents[2] / "configs" / "mentor" / "xauusd.toml"


def test_frozen_xauusd_periods() -> None:
    periods = load_periods(CONFIG)
    assert periods.evaluation_start == pd.Timestamp("2021-01-01", tz="UTC")
    assert periods.evaluation_end == pd.Timestamp("2026-06-28", tz="UTC")
    assert periods.holdout_start == pd.Timestamp("2025-02-12", tz="UTC")
    assert periods.problem_start == pd.Timestamp("2026-06-28", tz="UTC")
    share = (periods.evaluation_end - periods.holdout_start) / (
        periods.evaluation_end - periods.evaluation_start
    )
    assert share == 0.25


@pytest.mark.parametrize(
    ("instant", "period"),
    [
        ("2020-12-31 23:55", "outside"),
        ("2021-01-04 00:00", "in_sample"),
        ("2025-02-11 23:55", "in_sample"),
        ("2025-02-12 00:00", "holdout"),
        ("2026-06-26 20:55", "holdout"),
        ("2026-06-28 22:05", "problem"),
        ("2026-10-16 20:55", "problem"),
    ],
)
def test_classify(instant: str, period: str) -> None:
    assert load_periods(CONFIG).classify(pd.Timestamp(instant, tz="UTC")) == period


def test_excluded_2023_range() -> None:
    periods = load_periods(CONFIG)
    assert periods.classify(pd.Timestamp("2023-01-31 23:55", tz="UTC")) == "in_sample"
    assert periods.classify(pd.Timestamp("2023-02-01 00:00", tz="UTC")) == "excluded"
    assert periods.classify(pd.Timestamp("2023-07-31 23:55", tz="UTC")) == "excluded"
    assert periods.classify(pd.Timestamp("2023-08-01 00:00", tz="UTC")) == "in_sample"
    assert periods.in_sample_blocks() == (
        (pd.Timestamp("2021-01-01", tz="UTC"), pd.Timestamp("2023-02-01", tz="UTC")),
        (pd.Timestamp("2023-08-01", tz="UTC"), pd.Timestamp("2025-02-12", tz="UTC")),
    )


def test_walk_forward_windows_skip_the_excluded_range() -> None:
    windows = load_periods(CONFIG).walk_forward_windows(train_months=6, test_months=2)
    first, last = windows[0], windows[-1]
    assert (first.block, first.train_start, first.test_start, first.test_end) == (
        0,
        pd.Timestamp("2021-01-01", tz="UTC"),
        pd.Timestamp("2021-07-01", tz="UTC"),
        pd.Timestamp("2021-09-01", tz="UTC"),
    )
    block0 = [w for w in windows if w.block == 0]
    block1 = [w for w in windows if w.block == 1]
    assert len(block0) == 9 and block0[-1].test_end == pd.Timestamp("2023-01-01", tz="UTC")
    assert block1[0].train_start == pd.Timestamp("2023-08-01", tz="UTC")
    assert len(block1) == 6 and last.test_end == pd.Timestamp("2025-02-01", tz="UTC")
    excluded = (pd.Timestamp("2023-02-01", tz="UTC"), pd.Timestamp("2023-08-01", tz="UTC"))
    assert all(w.test_end <= excluded[0] or w.train_start >= excluded[1] for w in windows)
    with pytest.raises(ValueError, match="one month"):
        load_periods(CONFIG).walk_forward_windows(train_months=0)


def test_boundary_drift_and_bad_order_fail() -> None:
    periods = load_periods(CONFIG)
    with pytest.raises(ValueError, match="frozen rule"):
        replace(periods, holdout_start=pd.Timestamp("2025-03-01", tz="UTC"))
    with pytest.raises(ValueError, match="evaluation_start"):
        replace(periods, holdout_start=pd.Timestamp("2027-01-01", tz="UTC"))
    with pytest.raises(ValueError, match="problem"):
        replace(periods, problem_start=pd.Timestamp("2026-01-01", tz="UTC"))
    with pytest.raises(ValueError, match="holdout_fraction"):
        replace(periods, holdout_fraction=1.5)
    late = replace(periods.excluded[0], end=pd.Timestamp("2025-06-01", tz="UTC"))
    with pytest.raises(ValueError, match="Excluded"):
        replace(periods, excluded=(late,))


def test_naive_period_time_fails(tmp_path: Path) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(
        CONFIG.read_text(encoding="utf-8").replace(
            'evaluation_start = "2021-01-01T00:00:00Z"', 'evaluation_start = "2021-01-01T00:00:00"'
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="UTC offset"):
        load_periods(path)

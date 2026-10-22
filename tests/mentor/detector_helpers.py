"""Builders for small synthetic candle series used by the detector tests."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd
from pandas.tseries.frequencies import to_offset

from trading_agent.mentor.detectors import Candles

EPS = 1e-6


def make(
    rows: Sequence[tuple[float, float, float, float]],
    *,
    bar: str = "5min",
    segments: Sequence[int] | None = None,
    usable: Sequence[bool] | None = None,
) -> Candles:
    """Candles from (open, high, low, close) rows on a regular grid from 2024-01-08 00:00 UTC."""
    data = np.asarray(rows, dtype=np.float64).reshape(-1, 4)
    n = len(data)
    return Candles(
        open=data[:, 0].copy(),
        high=data[:, 1].copy(),
        low=data[:, 2].copy(),
        close=data[:, 3].copy(),
        open_time=pd.date_range("2024-01-08", periods=n, freq=bar, tz="UTC"),
        bar=pd.Timedelta(to_offset(bar)),
        segment=np.asarray(segments if segments is not None else [0] * n, dtype=np.int64),
        usable=np.asarray(usable if usable is not None else [True] * n, dtype=bool),
    )


def bar(low: float, high: float, *, up: bool = True) -> tuple[float, float, float, float]:
    """A candle spanning ``low..high`` with the body in the inner 60%."""
    span = high - low
    body_low, body_high = low + 0.2 * span, high - 0.2 * span
    return (body_low, high, low, body_high) if up else (body_high, high, low, body_low)


def random_walk(n: int, seed: int) -> Candles:
    rng = np.random.default_rng(seed)
    close = 100 + np.cumsum(rng.normal(0, 1, n)).round(3)
    open_ = np.r_[100.0, close[:-1]]
    high = np.maximum(open_, close) + rng.uniform(0, 1, n).round(3)
    low = np.minimum(open_, close) - rng.uniform(0, 1, n).round(3)
    return make(list(zip(open_, high, low, close, strict=True)))

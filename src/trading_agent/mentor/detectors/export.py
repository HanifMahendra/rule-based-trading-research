"""Detector chain per sweep, exported for the owner's visual check (spec R-Q4).

One row per sweep (long and short): the swept level, sweep type and low, the 4H bias, the 1H
context, the shift outcome and the CISD level with its first confirmation. This is a detector
report, not a trade list: order placement, TP selection and fills belong to the state machine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from trading_agent.market_data.calendars import Timeframe
from trading_agent.mentor.data.resample import SessionGrid, bucket_starts
from trading_agent.mentor.data.sessions import WIB
from trading_agent.mentor.detectors.htf import bias_at, bias_changes, bullish_context
from trading_agent.mentor.detectors.liquidity import levels
from trading_agent.mentor.detectors.series import Candles
from trading_agent.mentor.detectors.structure import find_shift, first_close_above, setup_cisd_level
from trading_agent.mentor.detectors.sweep import sweeps
from trading_agent.mentor.detectors.swings import (
    DojiRule,
    SwingSide,
    candle_directions,
    intermediate_swings,
    minor_swings,
)

COLUMNS = (
    "side", "sweep_type", "level", "level_anchor_utc", "level_anchor_wib", "penetration_utc",
    "penetration_wib", "sweep_known_utc", "sweep_known_wib", "sweep_extreme", "bias_4h",
    "context_1h", "shift_outcome", "shift_utc", "shift_wib", "shift_level", "cisd_level",
    "cisd_utc", "cisd_wib",
)


@dataclass(frozen=True)
class DetectorParams:
    eps: float = 1e-6
    k: int = 1
    shift_timeout: int = 36
    doji_rule: DojiRule = "abs_body"
    grid: SessionGrid = field(default_factory=SessionGrid)


def _times(prefix: str, instant: pd.Timestamp | None) -> dict[str, str | None]:
    if instant is None:
        return {f"{prefix}_utc": None, f"{prefix}_wib": None}
    return {
        f"{prefix}_utc": instant.isoformat(),
        f"{prefix}_wib": instant.tz_convert(WIB).isoformat(),
    }


def _side_rows(
    c5: Candles, c4: Candles, c1: Candles, side: str, params: DetectorParams
) -> list[dict[str, Any]]:
    eps = params.eps
    lows = minor_swings(c5, SwingSide.LOW, eps)
    highs = minor_swings(c5, SwingSide.HIGH, eps)
    found, _ = sweeps(c5, levels(c5, intermediate_swings(c5, lows, eps), eps), eps, params.k)
    directions = candle_directions(c5, eps, params.doji_rule)
    changes = bias_changes(c4, eps)
    context = bullish_context(c1, eps)
    hour_row = {ts: i for i, ts in enumerate(c1.open_time)}
    hours = bucket_starts(c5.open_time, Timeframe.H1, params.grid)
    opens, closes = c5.open_time, c5.close_time
    rows = []
    for s in found:
        shift = find_shift(c5, highs, s, eps, params.shift_timeout)
        cisd = setup_cisd_level(c5, directions, s.low_index)
        cisd_at = None
        if cisd is not None:
            stop = s.closeback_index + params.shift_timeout
            cisd_at = first_close_above(c5, cisd.level, s.low_index, stop, eps)
        context_row = hour_row.get(hours[s.penetration_index])
        shift_at = None
        if shift.outcome == "shift" and shift.index is not None:
            shift_at = closes[shift.index]
        rows.append(
            {
                "side": side,
                "sweep_type": s.sweep_type,
                "level": c5.price(s.level),
                **_times("level_anchor", opens[s.level_index]),
                **_times("penetration", opens[s.penetration_index]),
                **_times("sweep_known", closes[s.closeback_index]),
                "sweep_extreme": c5.price(s.low),
                "bias_4h": bias_at(c4, changes, closes[s.closeback_index]).name,
                "context_1h": bool(context[context_row]) if context_row is not None else False,
                "shift_outcome": shift.outcome,
                **_times("shift", shift_at),
                "shift_level": None if shift.level is None else c5.price(shift.level),
                "cisd_level": None if cisd is None else c5.price(cisd.level),
                **_times("cisd", None if cisd_at is None else closes[cisd_at]),
            }
        )
    return rows


def detection_report(
    c5: Candles, c4: Candles, c1: Candles, params: DetectorParams | None = None
) -> pd.DataFrame:
    """Rows for long sweeps (of SSL) and short sweeps (of BSL), ordered by penetration time.

    For shorts, ``bias_4h`` and ``context_1h`` are read on the mirrored candles, so BULLISH
    there means a bearish bias of the instrument; the column ``aligned`` states whether the bias
    points in the setup's direction.
    """
    params = params or DetectorParams()
    rows = _side_rows(c5, c4, c1, "long", params)
    rows += _side_rows(c5.mirror(), c4.mirror(), c1.mirror(), "short", params)
    frame = pd.DataFrame(rows)
    if frame.empty:
        return pd.DataFrame(columns=[*COLUMNS, "aligned"])
    frame["aligned"] = frame["bias_4h"] == "BULLISH"
    frame["bias_4h"] = frame.apply(
        lambda r: r["bias_4h"]
        if r["side"] == "long"
        else {"BULLISH": "BEARISH", "BEARISH": "BULLISH"}.get(r["bias_4h"], r["bias_4h"]),
        axis=1,
    )
    return frame.sort_values(["penetration_utc", "side"], kind="stable").reset_index(drop=True)

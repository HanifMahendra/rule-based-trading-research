"""Backtest engine: one position per instrument, periods and the holdout guard (spec R-E8,
R-V3a, R-V6, R-EN1 to R-EN5).

Every setup of both sides is built (stage 4) and labeled with its period. Placed setups are
taken in order of placement; while an order or position occupies the instrument, later ones are
``skipped_busy``. Setups of the holdout are dropped before any simulation unless the caller
passes an explicit holdout approval, and an approval is refused for any parameter set that is
not pre-registered (R-V8).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import pandas as pd

from trading_agent.mentor.periods import EvaluationPeriods, Period
from trading_agent.mentor.strategy.lifecycle import Trade, simulate
from trading_agent.mentor.strategy.market import SideMarket
from trading_agent.mentor.strategy.params import SetupParams
from trading_agent.mentor.strategy.setup import Setup, build_setups

SIDE_ORDER = {"long": 0, "short": 1}


@dataclass(frozen=True)
class SetupRecord:
    """One row of the trade log (R-P1, R-P2). Prices are instrument prices."""

    side: str
    period: Period
    status: str
    reason: str
    sweep_type: str
    level: float
    penetration_time: pd.Timestamp
    sweep_time: pd.Timestamp
    sweep_low: float
    decided_time: pd.Timestamp | None
    same_candle_shift: bool
    sl_extended: bool
    shift_time: pd.Timestamp | None = None
    shift_level: float | None = None
    cisd_level: float | None = None
    cisd_time: pd.Timestamp | None = None
    lowest_low: float | None = None
    order_time: pd.Timestamp | None = None
    entry: float | None = None
    stop: float | None = None
    target: float | None = None
    planned_rr: float | None = None
    fill_time: pd.Timestamp | None = None
    breakeven_time: pd.Timestamp | None = None
    exit_time: pd.Timestamp | None = None
    exit_price: float | None = None
    exit_type: str | None = None
    exit_note: str | None = None
    gross_r: float | None = None
    cost_r: float | None = None
    net_r: float | None = None


@dataclass(frozen=True)
class Simulated:
    """A simulated order in its side's frame (for baselines that reuse its geometry)."""

    market: SideMarket
    setup: Setup
    trade: Trade
    period: Period


@dataclass(frozen=True)
class RunResult:
    params: SetupParams
    records: tuple[SetupRecord, ...]
    holdout_included: bool
    simulated: tuple[Simulated, ...] = ()


def _period_time(market: SideMarket, setup: Setup) -> pd.Timestamp:
    """When the setup was decided: its order placement, else its rejection (R-V6)."""
    index = setup.placed_index if setup.placed_index is not None else setup.decided_index
    if index is None:
        index = setup.sweep.closeback_index
    return market.c5.close_time[index]


def _time(market: SideMarket, index: int | None) -> pd.Timestamp | None:
    return None if index is None else market.c5.close_time[index]


def _price(market: SideMarket, value: float | None) -> float | None:
    return None if value is None else market.c5.price(value)


def _record(
    market: SideMarket,
    setup: Setup,
    period: Period,
    status: str,
    reason: str,
    trade: Trade | None = None,
) -> SetupRecord:
    sweep, c5 = setup.sweep, market.c5
    exit_index = trade.exit_index if trade else None
    return SetupRecord(
        side=market.side,
        period=period,
        status=status,
        reason=reason,
        sweep_type=sweep.sweep_type,
        level=c5.price(sweep.level),
        penetration_time=c5.open_time[sweep.penetration_index],
        sweep_time=c5.close_time[sweep.closeback_index],
        sweep_low=c5.price(sweep.low),
        decided_time=_time(market, setup.decided_index),
        same_candle_shift=setup.same_candle_shift,
        sl_extended=setup.sl_extended,
        shift_time=_time(market, setup.shift_index),
        shift_level=_price(market, setup.shift_level),
        cisd_level=_price(market, setup.cisd_level),
        cisd_time=_time(market, setup.cisd_index),
        lowest_low=_price(market, setup.lowest_low),
        order_time=_time(market, setup.placed_index),
        entry=_price(market, setup.entry),
        stop=_price(market, setup.stop),
        target=_price(market, setup.target),
        planned_rr=setup.rr,
        # A fill or exit happens during its candle; the log shows that candle's close.
        fill_time=_time(market, trade.fill_index if trade else None),
        breakeven_time=_time(market, trade.breakeven_index if trade else None),
        exit_time=_time(market, exit_index),
        exit_price=_price(market, trade.exit_price if trade else None),
        exit_type=trade.exit_type if trade else None,
        exit_note=trade.exit_note if trade else None,
        gross_r=trade.gross_r if trade else None,
        cost_r=trade.cost_r if trade else None,
        net_r=trade.net_r if trade else None,
    )


def run_backtest(
    markets: Sequence[SideMarket],
    params: SetupParams,
    periods: EvaluationPeriods,
    *,
    holdout_approval: str | None = None,
) -> RunResult:
    """Build, label and simulate every setup of ``markets`` (long and mirrored short).

    ``holdout_approval`` is the owner's explicit approval text; without it, setups decided in
    the holdout are dropped before simulation (R-V3a). With it, ``params`` must equal one of
    ``periods.holdout_registered`` exactly, or nothing is built (R-V8).
    """
    include_holdout = bool(holdout_approval and holdout_approval.strip())
    if include_holdout and params not in periods.holdout_registered:
        raise PermissionError(
            "Parameter set is not pre-registered for the holdout (R-V8); an approval text "
            "does not change that"
        )
    labeled: list[tuple[SideMarket, Setup, Period]] = []
    for market in markets:
        for setup in build_setups(market, params):
            period = periods.classify(_period_time(market, setup))
            if period == "holdout" and not include_holdout:
                continue
            labeled.append((market, setup, period))

    records = [
        _record(market, setup, period, "rejected", setup.reason)
        for market, setup, period in labeled
        if setup.status != "placed"
    ]
    placed = sorted(
        ((m, s, p) for m, s, p in labeled if s.status == "placed"),
        key=lambda item: (
            item[1].placed_index,
            item[1].sweep.penetration_index,
            SIDE_ORDER[item[0].side],
        ),
    )
    busy_until = -1
    simulated: list[Simulated] = []
    for market, setup, period in placed:
        assert setup.placed_index is not None
        if setup.placed_index <= busy_until:
            records.append(_record(market, setup, period, "skipped_busy", "skipped_busy"))
            continue
        trade = simulate(market, setup, params)
        simulated.append(Simulated(market, setup, trade, period))
        busy_until = trade.end_index
        status = trade.outcome
        reason = trade.reason if trade.outcome == "cancelled" else (trade.exit_type or status)
        records.append(_record(market, setup, period, status, reason, trade))
    records.sort(key=lambda r: (r.sweep_time, SIDE_ORDER[r.side]))
    return RunResult(params, tuple(records), include_holdout, tuple(simulated))

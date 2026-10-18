"""Asset-agnostic round-trip trades and exposure derived from a backtest's fill history.

A round trip opens when a symbol's position leaves zero and closes when it returns to zero.
Its PnL is the sum of the ledger's net disposal PnL inside it (fees and entry basis included),
so partial rebalancing sales stay inside one trade instead of counting as separate "wins".
Quantities are signed, so the definition also covers short positions once the ledger supports
them; a single fill that flips the sign is rejected rather than silently split.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from trading_agent.backtest.accounting import CONTEXT, ZERO, Phase, Side
from trading_agent.backtest.engine import BacktestResult


@dataclass(frozen=True)
class RoundTrip:
    symbol: str
    entry_session: date
    exit_session: date
    holding_sessions: int
    pnl: Decimal
    fills: int


@dataclass(frozen=True)
class RoundTripMetrics:
    closed: int
    open: int
    win_rate: float | None
    profit_factor: float | None
    average_pnl: float | None
    average_holding_sessions: float | None
    median_holding_sessions: float | None


def round_trips(result: BacktestResult) -> tuple[tuple[RoundTrip, ...], int]:
    """Return closed round trips in exit order and the number still open at the end."""
    sessions = [s.event.session for s in result.snapshots if s.event.phase == Phase.CLOSE]
    position_of = {session: index for index, session in enumerate(sessions)}
    pnl_by_fill = {d.fill_id: d.pnl for d in result.ledger.disposals}
    state: dict[str, tuple[date, Decimal, Decimal, int]] = {}
    trips: list[RoundTrip] = []
    with localcontext(CONTEXT):
        for fill in result.ledger.fills:
            symbol = fill.order.symbol
            signed = fill.quantity if fill.order.side == Side.BUY else -fill.quantity
            entry, quantity, pnl, count = state.get(symbol, (fill.session, ZERO, ZERO, 0))
            updated = quantity + signed
            if quantity * updated < 0:
                raise ValueError("A fill may not flip a position through zero")
            pnl += pnl_by_fill.get(fill.id, ZERO)
            if updated == 0:
                trips.append(
                    RoundTrip(
                        symbol,
                        entry,
                        fill.session,
                        position_of[fill.session] - position_of[entry],
                        pnl,
                        count + 1,
                    )
                )
                state.pop(symbol, None)
            else:
                state[symbol] = (entry, updated, pnl, count + 1)
    return tuple(trips), len(state)


def round_trip_metrics(result: BacktestResult) -> RoundTripMetrics:
    trips, still_open = round_trips(result)
    pnl = [float(trip.pnl) for trip in trips]
    holding = [trip.holding_sessions for trip in trips]
    gains = sum(p for p in pnl if p > 0)
    losses = -sum(p for p in pnl if p < 0)
    return RoundTripMetrics(
        closed=len(trips),
        open=still_open,
        win_rate=sum(p > 0 for p in pnl) / len(pnl) if pnl else None,
        profit_factor=gains / losses if losses else None,
        average_pnl=statistics.fmean(pnl) if pnl else None,
        average_holding_sessions=statistics.fmean(holding) if holding else None,
        median_holding_sessions=float(statistics.median(holding)) if holding else None,
    )


def exposure(result: BacktestResult, warmup_sessions: int = 0) -> float:
    """Fraction of symbol-sessions holding a position at the close, after the warm-up."""
    closes = [s for s in result.snapshots if s.event.phase == Phase.CLOSE][warmup_sessions:]
    if not closes:
        raise ValueError("No sessions after the warm-up")
    held = sum(len(snapshot.positions) for snapshot in closes)
    return held / (len(closes) * len(closes[0].marks))

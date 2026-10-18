"""Explicit close-to-close metrics; undefined ratios are None."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from trading_agent.backtest.accounting import Phase
from trading_agent.backtest.engine import BacktestResult


@dataclass(frozen=True)
class Metrics:
    cumulative_return: float
    annualized_return: float
    annualized_volatility: float | None
    sharpe: float | None
    sortino: float | None
    maximum_drawdown: float
    maximum_sampled_event_drawdown: float
    win_rate: float | None
    profit_factor: float | None
    gross_two_way_turnover: float
    gross_traded_notional: float
    turnover_equity_denominator: float
    commissions: float
    slippage_cost: float
    execution_cost: float
    daily_periods: int
    disposal_count: int


def close_equity(result: BacktestResult) -> NDArray[np.float64]:
    """Initial cash followed by every CLOSE snapshot's equity."""
    closes = [float(s.equity) for s in result.snapshots if s.event.phase == Phase.CLOSE]
    if not closes:
        raise ValueError("No closing valuations")
    equity = np.array([float(result.ledger.initial_cash), *closes], dtype=float)
    if not np.isfinite(equity).all() or (equity < 0).any():
        raise ValueError("Invalid equity path for daily returns")
    if ((equity[:-1] == 0) & (equity[1:] != 0)).any():
        raise ValueError("Equity cannot recover from zero without external cash flows")
    return equity


def _returns(equity: NDArray[np.float64]) -> NDArray[np.float64]:
    # After complete loss, an absorbing 0 -> 0 session contributes zero return.
    return (
        np.divide(equity[1:], equity[:-1], out=np.ones(len(equity) - 1), where=equity[:-1] != 0)
        - 1
    )


def close_returns(result: BacktestResult) -> NDArray[np.float64]:
    """Close-to-close returns used by every Sharpe-type metric."""
    return _returns(close_equity(result))


def evaluate(result: BacktestResult, periods_per_year: int = 252) -> Metrics:
    if isinstance(periods_per_year, bool) or not isinstance(periods_per_year, int):
        raise ValueError("Annualization requires an integer")
    if periods_per_year <= 0:
        raise ValueError("Annualization must be positive")
    equity = close_equity(result)
    returns = _returns(equity)
    periods = len(returns)
    average = float(returns.mean())
    volatility = float(returns.std(ddof=1)) if periods > 1 else None
    downside = float(np.sqrt(np.mean(np.minimum(returns, 0) ** 2)))
    pnl = [float(d.pnl) for d in result.ledger.disposals]
    gains = sum(p for p in pnl if p > 0)
    losses = -sum(p for p in pnl if p < 0)
    fees = float(result.ledger.fees)
    slip = float(result.ledger.slippage)
    denominator = float(equity.mean())
    annual_return = float((equity[-1] / equity[0]) ** (periods_per_year / periods) - 1)
    if not math.isfinite(annual_return):
        raise ValueError("Annualized return exceeds report numeric range")
    return Metrics(
        cumulative_return=float(equity[-1] / equity[0] - 1),
        annualized_return=annual_return,
        annualized_volatility=volatility * math.sqrt(periods_per_year)
        if volatility is not None
        else None,
        sharpe=average / volatility * math.sqrt(periods_per_year) if volatility else None,
        sortino=average / downside * math.sqrt(periods_per_year) if downside else None,
        maximum_drawdown=float(np.max(1 - equity / np.maximum.accumulate(equity))),
        maximum_sampled_event_drawdown=max(float(s.drawdown) for s in result.snapshots),
        win_rate=sum(p > 0 for p in pnl) / len(pnl) if pnl else None,
        profit_factor=gains / losses if losses else None,
        gross_two_way_turnover=float(result.ledger.notional) / denominator,
        gross_traded_notional=float(result.ledger.notional),
        turnover_equity_denominator=denominator,
        commissions=fees,
        slippage_cost=slip,
        execution_cost=fees + slip,
        daily_periods=periods,
        disposal_count=len(pnl),
    )

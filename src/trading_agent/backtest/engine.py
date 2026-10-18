"""Daily next-observed-open simulator with a causal callback boundary."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import pairwise
from typing import Literal, Protocol

import pandas as pd

from trading_agent.backtest.accounting import (
    Costs,
    Event,
    Ledger,
    Order,
    Phase,
    RejectedFill,
    Side,
    Snapshot,
    number,
)
from trading_agent.governance import DatasetEvidence, DatasetTier, DataUse, require_data_use
from trading_agent.market_data.models import AdjustmentStatus
from trading_agent.market_data.validation import normalize_and_validate

DEFAULT_COSTS = Costs()


@dataclass(frozen=True)
class Intent:
    symbol: str
    side: Side
    quantity: Decimal

    def __post_init__(self) -> None:
        number(self.quantity, positive=True)
        if not self.symbol or not isinstance(self.side, Side):
            raise ValueError("Invalid intent")


class Strategy(Protocol):
    def __call__(self, history: pd.DataFrame, portfolio: Snapshot) -> Sequence[Intent]: ...


@dataclass(frozen=True)
class OrderOutcome:
    order: Order
    status: Literal["FILLED", "REJECTED", "EXPIRED"]
    event: Event
    reason: str


@dataclass(frozen=True)
class BacktestResult:
    price_mode: str
    production_validation_eligible: bool
    data_sha256: str
    strategy_version: str
    costs: Costs
    ledger: Ledger
    snapshots: tuple[Snapshot, ...]
    orders: tuple[OrderOutcome, ...]
    validation_tier: DatasetTier = field(default=DatasetTier.RESEARCH_ONLY, init=False)

    def __post_init__(self) -> None:
        if self.production_validation_eligible:
            raise ValueError("Synthetic research backtests cannot be production eligible")

    def require_use(self, use: DataUse) -> None:
        require_data_use(DatasetEvidence(self.data_sha256, self.validation_tier), use)


def prepare_bars(frame: pd.DataFrame) -> pd.DataFrame:
    """Reject ambiguous sessions/provenance; retain only validated raw inputs."""
    required = {
        "symbol",
        "timestamp",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "source",
        "adjustment_status",
    }
    if not frame.columns.is_unique or not required.issubset(frame.columns) or frame.empty:
        raise ValueError("Nonempty uniquely named OHLCV and provenance columns required")
    if frame[list(required)].isna().any().any():
        raise ValueError("Null market input")
    if set(frame["adjustment_status"]) != {"adjusted"}:
        raise ValueError("Only explicitly adjusted synthetic prices are supported")
    timestamps = pd.DatetimeIndex(frame["timestamp"])
    if str(timestamps.tz) != "UTC" or not timestamps.equals(timestamps.normalize()):
        raise ValueError("Session labels must be UTC midnight")
    if frame.duplicated(["symbol", "timestamp"]).any():
        raise ValueError("Duplicate symbol/session")
    groups: list[pd.DataFrame] = []
    sessions: tuple[pd.Timestamp, ...] | None = None
    for symbol, group in frame.groupby("symbol", sort=True):
        if not isinstance(symbol, str) or group["source"].nunique() != 1:
            raise ValueError("Each symbol requires one source")
        normalized = normalize_and_validate(
            group,
            symbol=symbol,
            source=str(group["source"].iloc[0]),
            adjustment_status=AdjustmentStatus.ADJUSTED,
        ).frame
        if normalized["symbol"].iloc[0] != symbol:
            raise ValueError("Symbols must already be canonical uppercase tickers")
        current = tuple(normalized["timestamp"])
        if sessions is not None and current != sessions:
            raise ValueError("Asynchronous panel: missing session bars; no stale marks allowed")
        sessions = current
        groups.append(normalized)
    return (
        pd.concat(groups, ignore_index=True)
        .sort_values(["timestamp", "symbol"])
        .reset_index(drop=True)
    )


def run_backtest(
    frame: pd.DataFrame,
    strategy: Strategy,
    *,
    price_mode: str,
    initial_cash: Decimal = Decimal("100000"),
    costs: Costs = DEFAULT_COSTS,
    strategy_version: str = "custom-v1",
    use: DataUse = DataUse.RESEARCH_EVALUATION,
) -> BacktestResult:
    if price_mode != "synthetic_adjusted":
        raise ValueError("Explicit synthetic_adjusted research mode is required")
    if not strategy_version.strip():
        raise ValueError("Strategy version is required")
    bars = prepare_bars(frame)
    digest = hashlib.sha256(bars.to_csv(index=False, lineterminator="\n").encode()).hexdigest()
    require_data_use(DatasetEvidence(digest), use)
    ledger = Ledger.start(initial_cash)
    pending: list[Order] = []
    outcomes: list[OrderOutcome] = []
    snapshots: list[Snapshot] = []
    sequence = 0
    # bars is sorted by (timestamp, symbol), so each session is one contiguous row block and
    # each prefix is the history so far. Prices convert once, from the same float64 values.
    symbols = [str(value) for value in bars["symbol"]]
    open_prices = [Decimal(str(value)) for value in bars["open"].to_numpy()]
    close_prices = [Decimal(str(value)) for value in bars["close"].to_numpy()]
    labels = bars["timestamp"]
    boundaries = [*labels.index[labels.ne(labels.shift())], len(bars)]
    for begin, observed in pairwise(boundaries):
        session = pd.Timestamp(str(labels.iloc[begin])).date()
        open_event = Event(session, Phase.OPEN)
        close_event = Event(session, Phase.CLOSE)
        opens = dict(zip(symbols[begin:observed], open_prices[begin:observed], strict=True))
        closes = dict(zip(symbols[begin:observed], close_prices[begin:observed], strict=True))
        # Stable sorting preserves submission sequence within each side.
        for order in sorted(pending, key=lambda item: item.side == Side.BUY):
            fill = costs.fill(order, session, opens[order.symbol])
            try:
                ledger = ledger.apply(fill)
            except RejectedFill as exc:
                outcomes.append(OrderOutcome(order, "REJECTED", open_event, str(exc)))
            else:
                outcomes.append(OrderOutcome(order, "FILLED", open_event, "next_observed_open"))
        pending = []
        ledger, opening = ledger.mark(open_event, opens)
        snapshots.append(opening)
        ledger, closing = ledger.mark(close_event, closes)
        snapshots.append(closing)
        # Copy protects the engine data from ordinary callback mutation. Extra input
        # columns were dropped by prepare_bars, so precomputed labels cannot leak here.
        history = bars.iloc[:observed].copy(deep=True)
        for intent in strategy(history, closing):
            if intent.symbol not in opens:
                raise ValueError("Strategy requested a symbol outside the panel")
            sequence += 1
            pending.append(
                Order(f"order-{sequence:08d}", intent.symbol, intent.side, intent.quantity, session)
            )
    for order in pending:
        outcomes.append(
            OrderOutcome(order, "EXPIRED", snapshots[-1].event, "end_of_data_no_next_open")
        )
    return BacktestResult(
        price_mode,
        False,
        digest,
        strategy_version,
        costs,
        ledger,
        tuple(snapshots),
        tuple(outcomes),
    )

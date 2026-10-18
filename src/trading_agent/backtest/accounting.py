"""Immutable, replayable long-only ledger. See docs/PHASE3_SPEC.md."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from enum import IntEnum, StrEnum

ZERO = Decimal(0)
ONE = Decimal(1)
CONTEXT = Context(prec=34, rounding=ROUND_HALF_EVEN)


def number(value: Decimal, *, positive: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError("A finite Decimal is required")
    if value < 0 or (positive and value == 0):
        raise ValueError("Value must be positive" if positive else "Value must be nonnegative")


def identity(left: Decimal, right: Decimal) -> None:
    if abs(left - right) > Decimal("1e-24") * max(ONE, abs(left), abs(right)):
        raise ValueError("Accounting identity violated")


class Phase(IntEnum):
    OPEN = 0
    CLOSE = 1


@dataclass(frozen=True, order=True)
class Event:
    session: date
    phase: Phase

    def __post_init__(self) -> None:
        if not isinstance(self.session, date) or isinstance(self.session, datetime):
            raise ValueError("Event requires a session date, not a wall-clock timestamp")
        if not isinstance(self.phase, Phase):
            raise ValueError("Invalid event phase")


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


@dataclass(frozen=True)
class Order:
    id: str
    symbol: str
    side: Side
    quantity: Decimal
    decision: date

    def __post_init__(self) -> None:
        if not self.id or not self.symbol or not isinstance(self.side, Side):
            raise ValueError("Invalid order identity or side")
        number(self.quantity, positive=True)
        Event(self.decision, Phase.CLOSE)


@dataclass(frozen=True)
class Fill:
    id: str
    order: Order
    session: date
    quantity: Decimal
    price: Decimal
    reference: Decimal
    fee: Decimal

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("Fill ID is required")
        Event(self.session, Phase.OPEN)
        if self.session <= self.order.decision:
            raise ValueError("Fill must occur strictly after the decision session")
        for value in (self.quantity, self.price, self.reference):
            number(value, positive=True)
        number(self.fee)
        if (self.order.side == Side.BUY and self.price < self.reference) or (
            self.order.side == Side.SELL and self.price > self.reference
        ):
            raise ValueError("This model only supports adverse or zero slippage")


@dataclass(frozen=True)
class Costs:
    commission_bps: Decimal = Decimal("1")
    slippage_bps: Decimal = Decimal("5")
    fixed_fee: Decimal = ZERO

    def __post_init__(self) -> None:
        for value in (self.commission_bps, self.slippage_bps, self.fixed_fee):
            number(value)
        if self.slippage_bps >= 10000:
            raise ValueError("Slippage must be less than 10000 bps")

    def fill(self, order: Order, session: date, reference: Decimal) -> Fill:
        number(reference, positive=True)
        with localcontext(CONTEXT):
            direction = ONE if order.side == Side.BUY else -ONE
            price = reference * (ONE + direction * self.slippage_bps / 10000)
            fee = self.fixed_fee + order.quantity * price * self.commission_bps / 10000
            return Fill(f"{order.id}:fill", order, session, order.quantity, price, reference, fee)


@dataclass(frozen=True)
class Position:
    symbol: str
    quantity: Decimal
    basis: Decimal

    @property
    def average_cost(self) -> Decimal:
        with localcontext(CONTEXT):
            return self.basis / self.quantity


@dataclass(frozen=True)
class Disposal:
    fill_id: str
    symbol: str
    quantity: Decimal
    pnl: Decimal


@dataclass(frozen=True)
class Snapshot:
    event: Event
    cash: Decimal
    positions: tuple[Position, ...]
    marks: tuple[tuple[str, Decimal], ...]
    equity: Decimal
    realized: Decimal
    unrealized: Decimal
    exposure: Decimal
    drawdown: Decimal
    fees: Decimal
    slippage: Decimal


class RejectedFill(ValueError):
    """Valid request that cannot be funded or exceeds long holdings."""


class _FillIndex:
    """Append-only fill lookups for one linear ledger lineage.

    It is a cache, not ledger state: it is never a dataclass field, so equality, reports and
    `asdict` are unchanged. Only the lineage tip (index count == its fill count) may use or
    extend it. Any other ledger rebuilds its own index from its fills, so branching stays exact.
    """

    __slots__ = ("count", "fill_position", "filled", "first_order_position")

    def __init__(self) -> None:
        self.count = 0
        self.fill_position: dict[str, int] = {}
        self.first_order_position: dict[str, int] = {}
        self.filled: dict[str, Decimal] = {}

    @classmethod
    def build(cls, fills: tuple[Fill, ...]) -> _FillIndex:
        index = cls()
        for fill in fills:
            index.append(fill)
        return index

    def append(self, fill: Fill) -> None:
        order_id = fill.order.id
        self.fill_position[fill.id] = self.count
        self.first_order_position.setdefault(order_id, self.count)
        with localcontext(CONTEXT):
            # Same left-to-right summation order as summing the fill history directly.
            self.filled[order_id] = self.filled.get(order_id, ZERO) + fill.quantity
        self.count += 1


@dataclass(frozen=True)
class Ledger:
    initial_cash: Decimal
    cash: Decimal
    positions: tuple[Position, ...] = ()
    realized: Decimal = ZERO
    fees: Decimal = ZERO
    slippage: Decimal = ZERO
    notional: Decimal = ZERO
    fills: tuple[Fill, ...] = ()
    disposals: tuple[Disposal, ...] = ()
    last_event: Event | None = None
    peak: Decimal = ZERO

    @classmethod
    def start(cls, cash: Decimal) -> Ledger:
        number(cash, positive=True)
        return cls(cash, cash, peak=cash)

    def validate(self) -> None:
        number(self.initial_cash, positive=True)
        for value in (self.cash, self.fees, self.slippage, self.notional):
            number(value)
        number(self.peak, positive=True)
        if not self.realized.is_finite() or self.peak < self.initial_cash:
            raise ValueError("Invalid realized PnL or peak")
        if len({p.symbol for p in self.positions}) != len(self.positions):
            raise ValueError("Duplicate positions")
        for p in self.positions:
            number(p.quantity, positive=True)
            number(p.basis, positive=True)
        with localcontext(CONTEXT):
            identity(
                self.cash + sum((p.basis for p in self.positions), ZERO),
                self.initial_cash + self.realized,
            )

    def _index(self) -> _FillIndex:
        index: _FillIndex | None = self.__dict__.get("_fill_index")
        if index is None or index.count != len(self.fills):
            index = _FillIndex.build(self.fills)
            object.__setattr__(self, "_fill_index", index)
        return index

    def _share_index(self, other: Ledger) -> Ledger:
        index = self.__dict__.get("_fill_index")
        if index is not None:
            object.__setattr__(other, "_fill_index", index)
        return other

    def apply(self, fill: Fill) -> Ledger:
        """Apply one incremental fill atomically, or return self on exact replay."""
        self.validate()
        index = self._index()
        # Equivalent to scanning the history in order: all stored fills of one order ID carry
        # identical orders, so the first conflicting order is at its first position, and a
        # fill-ID match at or before that position is examined first.
        position = index.fill_position.get(fill.id)
        order_position = index.first_order_position.get(fill.order.id)
        order_conflict = (
            order_position is not None and self.fills[order_position].order != fill.order
        )
        if position is not None and (
            not order_conflict or (order_position is not None and position <= order_position)
        ):
            if self.fills[position] != fill:
                raise ValueError("Conflicting fill ID")
            return self
        if order_conflict:
            raise ValueError("Conflicting order ID")
        event = Event(fill.session, Phase.OPEN)
        if self.last_event is not None and event < self.last_event:
            raise ValueError("Out-of-order fill")
        with localcontext(CONTEXT):
            filled = index.filled.get(fill.order.id, ZERO)
            if filled + fill.quantity > fill.order.quantity:
                raise ValueError("Cumulative fills exceed order quantity")
            positions = {p.symbol: p for p in self.positions}
            symbol = fill.order.symbol
            old = positions.get(symbol, Position(symbol, ZERO, ZERO))
            notional = fill.quantity * fill.price
            realized = self.realized
            disposals = self.disposals
            if fill.order.side == Side.BUY:
                cash = self.cash - notional - fill.fee
                if cash < 0:
                    raise RejectedFill("Insufficient cash including fees")
                positions[symbol] = Position(
                    symbol, old.quantity + fill.quantity, old.basis + notional + fill.fee
                )
            else:
                if fill.quantity > old.quantity:
                    raise RejectedFill("Sale exceeds long holdings")
                basis = (
                    old.basis
                    if fill.quantity == old.quantity
                    else old.basis * fill.quantity / old.quantity
                )
                pnl = notional - fill.fee - basis
                cash = self.cash + notional - fill.fee
                if cash < 0:
                    raise RejectedFill("Insufficient cash for sell fees")
                realized += pnl
                disposals += (Disposal(fill.id, symbol, fill.quantity, pnl),)
                if fill.quantity == old.quantity:
                    del positions[symbol]
                else:
                    positions[symbol] = Position(
                        symbol, old.quantity - fill.quantity, old.basis - basis
                    )
            result = replace(
                self,
                cash=cash,
                positions=tuple(positions[s] for s in sorted(positions)),
                realized=realized,
                fees=self.fees + fill.fee,
                slippage=self.slippage + abs(fill.quantity * (fill.price - fill.reference)),
                notional=self.notional + notional,
                fills=(*self.fills, fill),
                disposals=disposals,
                last_event=event,
            )
            result.validate()
            index.append(fill)  # self is no longer the tip; it rebuilds if reused.
            object.__setattr__(result, "_fill_index", index)
            return result

    def mark(self, event: Event, prices: Mapping[str, Decimal]) -> tuple[Ledger, Snapshot]:
        self.validate()
        if self.last_event is not None and event < self.last_event:
            raise ValueError("Out-of-order valuation")
        for price in prices.values():
            number(price, positive=True)
        if any(p.symbol not in prices for p in self.positions):
            raise ValueError("Missing fresh mark for holding")
        with localcontext(CONTEXT):
            market_value = sum((p.quantity * prices[p.symbol] for p in self.positions), ZERO)
            equity = self.cash + market_value
            unrealized = sum(
                (p.quantity * prices[p.symbol] - p.basis for p in self.positions), ZERO
            )
            identity(equity - self.initial_cash, self.realized + unrealized)
            peak = max(self.peak, equity)
            snapshot = Snapshot(
                event,
                self.cash,
                self.positions,
                tuple(sorted(prices.items())),
                equity,
                self.realized,
                unrealized,
                market_value / equity if equity else ZERO,
                ONE - equity / peak,
                self.fees,
                self.slippage,
            )
            return self._share_index(replace(self, last_event=event, peak=peak)), snapshot

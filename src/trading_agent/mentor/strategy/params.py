"""Setup parameters (spec section 7). Defaults are the owner's values or PROVISIONAL ones."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

from trading_agent.mentor.data.resample import SessionGrid
from trading_agent.mentor.detectors.swings import DojiRule
from trading_agent.mentor.instruments import XAUUSD_HISTDATA, InstrumentSpec

SweepVariant = Literal["TBS_only", "ANY"]
TpSource = Literal["5m", "1h"]
Breakeven = Literal["structure", "plus_1r"]
SlAnchor = Literal["lowest_until_order", "sweep_low"]
CancelC = Literal["any", "off"]


@dataclass(frozen=True)
class SetupParams:
    sweep_variant: SweepVariant = "ANY"
    k: int = 1
    context_1h: bool = True
    context_valid_h: int = 2
    tp_source: TpSource = "5m"
    shift_timeout: int = 36
    doji_rule: DojiRule = "abs_body"
    cancel_a: bool = True
    cancel_c: CancelC = "off"
    buffer_atr: float = 0.0
    atr_period: int = 14
    min_rr: float = 1.5
    timeout_n: int = 48
    breakeven: Breakeven = "structure"
    sl_anchor: SlAnchor = "lowest_until_order"
    spread: float = 0.30
    commission: float = 0.0
    fill_through_price: float = 0.0
    sl_slippage_ticks: int = 0
    instrument: InstrumentSpec = field(default=XAUUSD_HISTDATA)
    grid: SessionGrid = field(default_factory=SessionGrid)

    def __post_init__(self) -> None:
        choices = {
            "sweep_variant": ("TBS_only", "ANY"),
            "tp_source": ("5m", "1h"),
            "doji_rule": ("abs_body", "body_10pct"),
            "breakeven": ("structure", "plus_1r"),
            "sl_anchor": ("lowest_until_order", "sweep_low"),
            "cancel_c": ("any", "off"),
        }
        for name, allowed in choices.items():
            if getattr(self, name) not in allowed:
                raise ValueError(f"{name} must be one of {allowed}")
        if not isinstance(self.context_1h, bool) or not isinstance(self.cancel_a, bool):
            raise ValueError("context_1h and cancel_a must be booleans")
        if self.k < 0 or self.shift_timeout < 0 or self.timeout_n < 1:
            raise ValueError("k and shift_timeout must be >= 0 and timeout_n >= 1")
        if self.context_valid_h < 0 or self.atr_period < 1:
            raise ValueError("context_valid_h must be >= 0 and atr_period >= 1")
        if self.buffer_atr < 0 or self.min_rr < 0 or self.spread < 0 or self.commission < 0:
            raise ValueError("buffer_atr, min_rr, spread and commission must be non-negative")
        if self.fill_through_price < 0 or self.sl_slippage_ticks < 0:
            raise ValueError("fill_through_price and sl_slippage_ticks must be non-negative")

    @property
    def eps(self) -> float:
        return self.instrument.price_epsilon

    @property
    def cost(self) -> float:
        """Round-trip cost per trade in price units (R-E4)."""
        return self.spread + self.commission

    def describe(self) -> dict[str, object]:
        """Flat, JSON-ready description for trade logs and the experiment log."""
        values = asdict(self)
        values["instrument"] = self.instrument.symbol
        values["tick_size"] = self.instrument.tick_size
        values["grid"] = f"{self.grid.anchor.strftime('%H:%M')} {self.grid.timezone}"
        return values

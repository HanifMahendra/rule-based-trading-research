from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from detector_helpers import bar
from pandas.tseries.frequencies import to_offset

from trading_agent.mentor.detectors import Candles
from trading_agent.mentor.strategy.lifecycle import simulate
from trading_agent.mentor.strategy.market import SideMarket, prepare_market, prepare_side
from trading_agent.mentor.strategy.params import SetupParams
from trading_agent.mentor.strategy.setup import build_setups

Row = tuple[float, float, float, float]

# Structure before the sweep: an intermediate swing high at 10.0 (the TP) and an intermediate
# swing low at 4.0 (the SSL, confirmed at index 13 = 7 + 6).
PREFIX: list[Row] = [
    (8.0, 8.5, 7.8, 8.2),
    (8.2, 9.0, 8.0, 8.8),
    (8.8, 8.9, 8.3, 8.4),
    (8.4, 10.0, 8.3, 9.8),
    (9.8, 9.9, 9.0, 9.2),
    (9.2, 9.5, 8.6, 8.7),
    (8.7, 9.6, 8.0, 8.2),
    (7.0, 7.5, 6.0, 7.2),
    (7.2, 7.4, 5.0, 5.5),
    (5.5, 7.0, 5.4, 6.8),
    (6.8, 7.0, 4.0, 4.5),
    (4.5, 6.5, 4.8, 6.2),
    (6.2, 6.4, 4.5, 4.8),
    (4.8, 7.0, 5.0, 6.9),
]
SWEEP: Row = (6.8, 6.9, 3.8, 6.0)  # index 14: TBS of the SSL 4.0, low 3.8, bearish
SHIFT: Row = (6.0, 7.3, 5.9, 7.2)  # index 15: closes above 7.0 (shift) and above 6.8 (CISD)
PLACED = 15
PARAMS = SetupParams(context_1h=False, spread=0.0, min_rr=1.0)


def _candles(rows: list[Row], start: str, freq: str, segments: list[int] | None = None) -> Candles:
    data = np.asarray(rows, dtype=np.float64)
    n = len(data)
    return Candles(
        open=data[:, 0].copy(),
        high=data[:, 1].copy(),
        low=data[:, 2].copy(),
        close=data[:, 3].copy(),
        open_time=pd.date_range(start, periods=n, freq=freq, tz="UTC"),
        bar=pd.Timedelta(to_offset(freq)),
        segment=np.asarray(segments or [0] * n, dtype=np.int64),
        usable=np.ones(n, dtype=bool),
    )


def _hourly(c5: Candles) -> Candles:
    frame = pd.DataFrame(
        {"o": c5.open, "h": c5.high, "l": c5.low, "c": c5.close}, index=c5.open_time
    )
    hours = frame.groupby(frame.index.floor("h")).agg(
        o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last")
    )
    rows = list(hours.itertuples(index=False, name=None))
    return _candles(rows, str(hours.index[0].tz_localize(None)), "1h")  # type: ignore[arg-type]


BULLISH_4H = [bar(5, 6), bar(5, 8), bar(4, 7), (6.0, 9.0, 5.5, 8.5)]  # bullish at its close
BEARISH_4H = [bar(5, 6), bar(4, 6), bar(5, 6), (5.5, 5.6, 3.0, 3.2)]  # bearish at its close


def _market(
    after: list[Row],
    *,
    params: SetupParams = PARAMS,
    four_hour: list[Row] = BULLISH_4H,
    segments: list[int] | None = None,
) -> SideMarket:
    rows = [*PREFIX, SWEEP, SHIFT, *after]
    c5 = _candles(rows, "2024-01-08 00:00", "5min", segments)
    c4 = _candles(four_hour, "2024-01-07 04:00", "4h")
    return prepare_side("long", c5, c4, _hourly(c5), params)


def _placed(market: SideMarket, params: SetupParams = PARAMS):  # type: ignore[no-untyped-def]
    (setup,) = [s for s in build_setups(market, params) if s.sweep.penetration_index == 14]
    return setup


# --- setup construction ----------------------------------------------------------------------


def test_setup_is_placed_with_entry_stop_target() -> None:
    setup = _placed(_market([]))
    assert (setup.status, setup.placed_index, setup.sweep.sweep_type) == ("placed", PLACED, "TBS")
    assert (setup.shift_index, setup.shift_level, setup.cisd_index) == (15, 7.0, 15)
    assert (setup.entry, setup.stop, setup.target) == (6.8, 3.8, 10.0)
    assert setup.rr == pytest.approx(3.2 / 3.0)
    assert not setup.same_candle_shift and not setup.sl_extended


def test_rejections() -> None:
    assert _placed(_market([], four_hour=BEARISH_4H)).reason == "bias_not_aligned"
    rr = replace(PARAMS, min_rr=1.5)
    assert _placed(_market([], params=rr), rr).reason == "rr_below_min"
    costly = replace(PARAMS, spread=0.5)  # (3.2 - 0.5) / (3.0 + 0.5) < 1
    assert _placed(_market([], params=costly), costly).reason == "rr_below_min"
    tbs_only = replace(PARAMS, sweep_variant="TBS_only")
    assert _placed(_market([], params=tbs_only), tbs_only).status == "placed"


def test_lowest_low_before_the_order_sets_the_stop_by_default() -> None:
    # The shift candle wicks to 3.6 (below the sweep low 3.8) but closes above it.
    rows = [*PREFIX, SWEEP, (6.0, 7.3, 3.6, 7.2)]
    c5 = _candles(rows, "2024-01-08 00:00", "5min")
    c4 = _candles(BULLISH_4H, "2024-01-07 04:00", "4h")
    default = _placed(prepare_side("long", c5, c4, _hourly(c5), PARAMS))
    assert (default.stop, default.sl_extended) == (3.6, True)
    variant = replace(PARAMS, sl_anchor="sweep_low")
    assert _placed(prepare_side("long", c5, c4, _hourly(c5), variant), variant).stop == 3.8
    # R:R after costs uses the widened stop: (10 - 6.8) / (6.8 - 3.6) = 1.0 instead of 3.2 / 3.0.
    assert default.rr == pytest.approx(1.0)
    strict = replace(PARAMS, min_rr=1.05)
    widened = _placed(prepare_side("long", c5, c4, _hourly(c5), strict), strict)
    assert (widened.reason, widened.stop) == ("rr_below_min", 3.6)
    original = replace(strict, sl_anchor="sweep_low")
    assert _placed(prepare_side("long", c5, c4, _hourly(c5), original), original).status == "placed"


def test_atr_buffer_widens_the_stop_or_rejects_without_atr() -> None:
    buffered = replace(PARAMS, buffer_atr=0.1, atr_period=3, min_rr=0.5)
    setup = _placed(_market([], params=buffered), buffered)
    market = _market([], params=buffered)
    assert setup.stop == pytest.approx(3.8 - 0.1 * market.atr[PLACED])
    long_atr = replace(PARAMS, buffer_atr=0.1, atr_period=200)
    assert _placed(_market([], params=long_atr), long_atr).reason == "no_atr"


def test_context_waits_for_the_hour_close_and_can_reject() -> None:
    # The 01:00 hour (rows 12..23) holds the sweep (low 3.8) of the 00:00 hour's low (4.0).
    params = replace(PARAMS, context_1h=True)
    calm = [(7.2, 7.4, 7.1, 7.3)] * 8  # rows 16..23; the hour closes at 7.3 > 4.0
    setup = _placed(_market(calm, params=params), params)
    assert (setup.status, setup.context_index, setup.placed_index) == ("placed", 23, 23)
    weak = [*calm[:7], (7.3, 7.3, 3.85, 3.9)]  # the hour closes at 3.9 < 4.0: no context
    assert _placed(_market(weak, params=params), params).reason == "no_context"
    unknown = _placed(_market(calm[:3], params=params), params)  # the hour has not closed yet
    assert unknown.reason == "undecided"


def test_waiting_for_the_context_can_invalidate_or_hit_a_data_hole() -> None:
    params = replace(PARAMS, context_1h=True)
    calm = [(7.2, 7.4, 7.1, 7.3)] * 8
    broken = [*calm[:3], (7.0, 7.1, 3.5, 3.7), *calm[4:]]  # closes below the sweep low 3.8
    assert _placed(_market(broken, params=params), params).reason == "invalidated"
    holed = _market(calm, params=params, segments=[0] * 19 + [1] * 5)
    assert _placed(holed, params).reason == "segment_end"


def test_one_hour_target_needs_a_one_hour_swing() -> None:
    params = replace(PARAMS, tp_source="1h")
    # Two hours of data hold no 1H intermediate swing high, so there is no 1H target.
    assert _placed(_market([], params=params), params).reason == "no_target"


# --- order lifecycle ---------------------------------------------------------------------------


def _trade(after: list[Row], params: SetupParams = PARAMS, **kwargs: object):  # type: ignore[no-untyped-def]
    market = _market(after, params=params, **kwargs)  # type: ignore[arg-type]
    return simulate(market, _placed(market, params), params), market


def test_fill_then_take_profit() -> None:
    trade, _ = _trade([(7.2, 7.4, 6.7, 7.0), (7.0, 10.1, 6.9, 9.9)])
    assert (trade.outcome, trade.fill_index, trade.exit_index, trade.exit_type) == (
        "filled", 16, 17, "TP"
    )
    assert trade.gross_r == pytest.approx((10.0 - 6.8) / 3.0)
    assert trade.net_r == trade.gross_r


def test_cost_reduces_r() -> None:
    params = replace(PARAMS, spread=0.3, min_rr=0.5)
    trade, _ = _trade([(7.2, 7.4, 6.7, 7.0), (7.0, 10.1, 6.9, 9.9)], params)
    assert trade.cost_r == pytest.approx(0.1)
    assert trade.net_r == pytest.approx(trade.gross_r - 0.1)


def test_cancel_a_when_tp_is_touched_first() -> None:
    trade, _ = _trade([(7.2, 10.2, 7.1, 9.0)])
    assert (trade.outcome, trade.reason, trade.end_index) == ("cancelled", "a_tp_touched", 16)
    both, _ = _trade([(7.2, 10.2, 6.7, 9.0)])
    assert both.reason == "a_tp_touched"  # same candle: TP assumed first


def test_cancel_a_off_fills_but_takes_no_tp_in_the_fill_candle() -> None:
    params = replace(PARAMS, cancel_a=False)
    trade, _ = _trade([(7.2, 10.2, 6.7, 9.0), (9.0, 10.3, 8.9, 10.0)], params)
    assert (trade.fill_index, trade.exit_index, trade.exit_type) == (16, 17, "TP")


def test_fill_through_requires_trading_beyond_the_limit() -> None:
    params = replace(PARAMS, fill_through_price=0.01, timeout_n=1)
    touch_only, _ = _trade([(7.2, 7.4, 6.8, 7.0)], params)
    assert (touch_only.outcome, touch_only.reason) == ("cancelled", "e_timeout")
    through, _ = _trade([(7.2, 7.4, 6.79, 7.0), (7.0, 10.1, 6.9, 9.9)], params)
    assert through.outcome == "filled"


def test_cancel_b_c_d_e_and_data_hole() -> None:
    wide = replace(PARAMS, fill_through_price=5.0)  # keeps the order unfilled to reach rule b
    trade, _ = _trade([(7.2, 7.4, 3.0, 3.5)], wide)
    assert trade.reason == "b_close_below_sweep_low"
    opposite = [
        (7.2, 7.3, 7.1, 7.2),  # doji ends the bullish run that started at the shift
        (7.2, 7.8, 7.15, 7.7),
        (7.7, 7.9, 7.6, 7.85),
        (7.85, 7.9, 7.0, 7.1),  # closes below 7.2, the open of the bullish run: bearish CISD
    ]
    trade, _ = _trade(opposite, replace(PARAMS, cancel_c="any"))
    assert (trade.reason, trade.end_index) == ("c_opposite_cisd", 19)
    ignored, _ = _trade(opposite)  # default cancel_c = "off" (owner decision 2026-10-20)
    assert ignored.outcome == "pending_at_end"
    assert SetupParams().cancel_c == "off"
    market = _market([(7.2, 7.4, 7.1, 7.3), (7.3, 7.5, 7.2, 7.4)])
    market.bias[17] = -1
    assert simulate(market, _placed(market), PARAMS).reason == "d_bias_reversed"
    timeout = replace(PARAMS, timeout_n=2)
    trade, _ = _trade([(7.2, 7.4, 7.1, 7.3), (7.3, 7.5, 7.2, 7.4), (7.4, 7.5, 7.3, 7.4)], timeout)
    assert (trade.reason, trade.end_index) == ("e_timeout", 17)
    segments = [0] * 17 + [1]
    trade, _ = _trade([(7.2, 7.4, 7.1, 7.3), (7.3, 7.5, 7.2, 7.4)], segments=segments)
    assert (trade.reason, trade.end_index) == ("data_hole", 16)
    pending, _ = _trade([(7.2, 7.4, 7.1, 7.3)])
    assert pending.outcome == "pending_at_end"


# --- position management ---------------------------------------------------------------------


def test_stop_in_the_fill_candle() -> None:
    trade, _ = _trade([(7.2, 7.3, 3.5, 4.0)])
    assert (trade.fill_index, trade.exit_index, trade.exit_type) == (16, 16, "SL")
    assert trade.gross_r == pytest.approx(-1.0)


def test_structure_breakeven_then_exit_at_entry() -> None:
    after = [
        (7.2, 7.5, 6.7, 7.4),  # 16: fill
        (7.4, 8.0, 7.3, 7.9),  # 17: minor high 8.0, confirmed at 18
        (7.9, 7.95, 7.5, 7.6),  # 18
        (7.6, 8.3, 7.55, 8.2),  # 19: closes above 8.0 -> break-even from 20
        (8.2, 8.25, 6.7, 6.9),  # 20: back to the entry
    ]
    trade, _ = _trade(after)
    assert (trade.breakeven_index, trade.exit_index, trade.exit_type) == (19, 20, "BE")
    assert trade.gross_r == pytest.approx(0.0)


def test_plus_one_r_breakeven_and_sl_before_tp() -> None:
    params = replace(PARAMS, breakeven="plus_1r")
    after = [(7.2, 7.5, 6.7, 7.4), (7.4, 9.9, 7.3, 9.0), (9.0, 9.1, 6.5, 6.6)]
    trade, _ = _trade(after, params)
    assert (trade.breakeven_index, trade.exit_type, trade.exit_price) == (17, "BE", 6.8)
    both, _ = _trade([(7.2, 7.5, 6.7, 7.4), (7.4, 10.5, 3.0, 9.0)])
    assert (both.exit_type, both.exit_price) == ("SL", 3.8)


def test_gap_open_beyond_the_stop_or_the_target() -> None:
    trade, _ = _trade([(7.2, 7.5, 6.7, 7.4), (3.0, 3.5, 2.5, 3.2)])
    assert (trade.exit_price, trade.exit_note) == (3.0, "gap_open")
    trade, _ = _trade([(7.2, 7.5, 6.7, 7.4), (11.0, 11.5, 10.5, 11.2)])
    assert (trade.exit_type, trade.exit_price, trade.exit_note) == ("TP", 10.0, "gap_open")


def test_data_hole_in_position_and_open_at_end() -> None:
    segments = [0] * 17 + [1]
    trade, _ = _trade([(7.2, 7.5, 6.7, 7.4), (7.4, 7.6, 7.3, 7.5)], segments=segments)
    assert (trade.exit_type, trade.exit_note, trade.exit_price) == ("SL", "data_hole", 3.8)
    still, _ = _trade([(7.2, 7.5, 6.7, 7.4), (7.4, 7.6, 7.3, 7.5)])
    assert (still.outcome, still.exit_type) == ("filled", "open_at_end")


def test_slippage_ticks_on_the_stop() -> None:
    params = replace(PARAMS, sl_slippage_ticks=10)
    trade, _ = _trade([(7.2, 7.3, 3.5, 4.0)], params)
    assert trade.exit_price == pytest.approx(3.8 - 10 * params.instrument.tick_size)


def test_only_placed_setups_can_be_simulated() -> None:
    market = _market([], four_hour=BEARISH_4H)
    with pytest.raises(ValueError, match="placed"):
        simulate(market, _placed(market), PARAMS)


# --- symmetry ----------------------------------------------------------------------------------


def test_short_side_is_the_mirror_of_the_long_side() -> None:
    rows = [*PREFIX, SWEEP, SHIFT, (7.2, 7.4, 6.7, 7.0), (7.0, 10.1, 6.9, 9.9)]
    c5 = _candles(rows, "2024-01-08 00:00", "5min")
    c4 = _candles(BULLISH_4H, "2024-01-07 04:00", "4h")
    long_side, _ = prepare_market(c5, c4, _hourly(c5), PARAMS)
    _, short_of_mirror = prepare_market(c5.mirror(), c4.mirror(), _hourly(c5.mirror()), PARAMS)
    longs = build_setups(long_side, PARAMS)
    shorts = build_setups(short_of_mirror, PARAMS)
    assert [(s.reason, s.placed_index, s.entry, s.stop, s.target) for s in longs] == [
        (s.reason, s.placed_index, s.entry, s.stop, s.target) for s in shorts
    ]
    placed = [s for s in longs if s.status == "placed"]
    mirrored = [s for s in shorts if s.status == "placed"]
    assert len(placed) == len(mirrored) >= 1
    for one, other in zip(placed, mirrored, strict=True):
        mine, theirs = simulate(long_side, one, PARAMS), simulate(short_of_mirror, other, PARAMS)
        assert (mine.exit_index, mine.net_r) == (theirs.exit_index, theirs.net_r)


def _aggregate(c5: Candles, freq: str) -> Candles:
    frame = pd.DataFrame(
        {"o": c5.open, "h": c5.high, "l": c5.low, "c": c5.close}, index=c5.open_time
    )
    grouped = frame.groupby(frame.index.floor(freq)).agg(
        o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last")
    )
    rows = list(grouped.itertuples(index=False, name=None))
    return _candles(rows, str(grouped.index[0].tz_localize(None)), freq)  # type: ignore[arg-type]


@pytest.mark.parametrize("context", [False, True])
def test_state_machine_is_prefix_equivalent(context: bool) -> None:
    """Setups and trades decided by the close of candle ``cut - 1`` do not depend on later data.

    Higher-timeframe candles are built only from the 5M candles of the prefix.
    """
    rng = np.random.default_rng(21)
    n = 2400
    close = 100 + np.cumsum(rng.normal(0, 0.6, n)).round(3)
    open_ = np.r_[100.0, close[:-1]]
    high = np.maximum(open_, close) + rng.uniform(0, 0.6, n).round(3)
    low = np.minimum(open_, close) - rng.uniform(0, 0.6, n).round(3)
    full = _candles(list(zip(open_, high, low, close, strict=True)), "2024-01-08", "5min")
    params = replace(PARAMS, context_1h=context, min_rr=0.5)

    def run(c5: Candles) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
        c4, c1 = _aggregate(c5, "4h"), _aggregate(c5, "1h")
        setups, trades = [], []
        for market in prepare_market(c5, c4, c1, params):
            for setup in build_setups(market, params):
                if setup.reason == "undecided":
                    continue
                setups.append((market.side, setup.sweep.penetration_index, setup.reason,
                               setup.decided_index, setup.entry, setup.stop, setup.target))
                if setup.status == "placed":
                    trade = simulate(market, setup, params)
                    if trade.outcome != "pending_at_end" and trade.exit_type != "open_at_end":
                        trades.append((market.side, trade.reason, trade.end_index, trade.net_r))
        return setups, trades

    full_setups, full_trades = run(full)
    assert any(s[2] == "placed" for s in full_setups)
    for cut in (900, 1700):
        # A 4H/1H candle that is still forming at the cut differs between the two runs, so
        # compare only what was decided before the last complete 4H candle of the prefix.
        known = cut - 1 - 48
        setups, trades = run(full.head(cut))
        assert [s for s in setups if s[3] is not None and s[3] <= known] == [
            s for s in full_setups if s[3] is not None and s[3] <= known
        ]
        assert [t for t in trades if t[2] <= known] == [t for t in full_trades if t[2] <= known]


@pytest.mark.parametrize(
    "bad",
    [
        {"k": -1},
        {"timeout_n": 0},
        {"context_valid_h": -1},
        {"atr_period": 0},
        {"min_rr": -0.1},
        {"spread": -0.1},
        {"fill_through_price": -0.01},
        {"sl_slippage_ticks": -1},
    ],
)
def test_invalid_parameters_fail(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        SetupParams(**bad)  # type: ignore[arg-type]


def test_parameter_description_is_flat() -> None:
    described = SetupParams().describe()
    assert described["instrument"] == "XAUUSD"
    assert described["tick_size"] == 0.001
    assert described["grid"] == "17:00 America/New_York"
    assert SetupParams(spread=0.2, commission=0.05).cost == pytest.approx(0.25)

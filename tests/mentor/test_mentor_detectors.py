from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
import pytest
from detector_helpers import EPS, bar, make, random_walk

from trading_agent.mentor.detectors import (
    BEARISH,
    BULLISH,
    DOJI,
    Bias,
    SwingSide,
    atr,
    bias_at,
    bias_changes,
    bullish_context,
    candle_directions,
    cisd_events,
    find_shift,
    first_close_above,
    intermediate_swings,
    levels,
    minor_swings,
    setup_cisd_level,
    sweeps,
)
from trading_agent.mentor.detectors.liquidity import _first_below

# --- candle directions (R-C1, R-C2) ---------------------------------------------------------


def test_candle_directions_with_epsilon_and_body_rule() -> None:
    candles = make(
        [
            (10.0, 11.0, 9.0, 10.5),  # bullish
            (10.5, 11.0, 9.0, 10.0),  # bearish
            (10.0, 11.0, 9.0, 10.0 + 5e-7),  # doji within epsilon
            (10.0, 12.0, 8.0, 10.3),  # body 0.3 of range 4.0: doji only under body_10pct
        ]
    )
    assert list(candle_directions(candles, EPS)) == [BULLISH, BEARISH, DOJI, BULLISH]
    assert list(candle_directions(candles, EPS, "body_10pct")) == [BULLISH, BEARISH, DOJI, DOJI]
    with pytest.raises(ValueError, match="doji"):
        candle_directions(candles, EPS, "other")


# --- swings (R-S1 to R-S4) -------------------------------------------------------------------


def test_minor_swing_is_strict_and_confirmed_by_the_right_candle() -> None:
    candles = make([bar(1, 2), bar(1, 3), bar(1, 2.5), bar(1, 3), bar(1, 3), bar(1, 2)])
    highs = minor_swings(candles, SwingSide.HIGH, EPS)
    # Index 1 is a swing; 3 and 4 tie, so neither is.
    assert [(s.index, s.price, s.confirmed_index) for s in highs] == [(1, 3.0, 2)]


def test_ties_within_epsilon_are_not_swings() -> None:
    candles = make([bar(1, 2), bar(1, 2 + 5e-7), bar(1, 2)])
    assert minor_swings(candles, SwingSide.HIGH, EPS) == ()


def test_swing_needs_usable_candles_in_one_segment() -> None:
    rows = [bar(1, 2), bar(1, 3), bar(1, 2)]
    assert minor_swings(make(rows, usable=[True, True, False]), SwingSide.HIGH, EPS) == ()
    assert minor_swings(make(rows, segments=[0, 0, 1]), SwingSide.HIGH, EPS) == ()


def test_minor_swing_lows() -> None:
    candles = make([bar(5, 9), bar(3, 9), bar(4, 9)])
    (low,) = minor_swings(candles, SwingSide.LOW, EPS)
    assert (low.index, low.price, low.confirmed_index) == (1, 3.0, 2)


def test_intermediate_swing_is_confirmed_with_the_next_minor_swing() -> None:
    highs = [2, 5, 2, 7, 2, 6, 2, 8, 2]  # minor highs at 1 (5), 3 (7), 5 (6), 7 (8)
    candles = make([bar(1, h) for h in highs])
    minors = minor_swings(candles, SwingSide.HIGH, EPS)
    assert [s.index for s in minors] == [1, 3, 5, 7]
    (middle,) = intermediate_swings(candles, minors, EPS)
    assert (middle.index, middle.price, middle.confirmed_index, middle.intermediate) == (
        3,
        7.0,
        6,
        True,
    )


def test_intermediate_swing_not_across_segments() -> None:
    highs = [2, 5, 2, 7, 2, 6, 2]
    candles = make([bar(1, h) for h in highs], segments=[0, 0, 0, 0, 0, 1, 1])
    minors = minor_swings(candles, SwingSide.HIGH, EPS)
    assert intermediate_swings(candles, minors, EPS) == ()


def test_mirror_turns_lows_into_highs() -> None:
    candles = random_walk(300, seed=1)
    lows = minor_swings(candles, SwingSide.LOW, EPS)
    mirrored_highs = minor_swings(candles.mirror(), SwingSide.HIGH, EPS)
    assert [(s.index, s.confirmed_index) for s in lows] == [
        (s.index, s.confirmed_index) for s in mirrored_highs
    ]
    assert [s.price for s in lows] == [candles.mirror().price(s.price) for s in mirrored_highs]


# --- liquidity -------------------------------------------------------------------------------


def test_first_below_matches_brute_force() -> None:
    rng = np.random.default_rng(7)
    values = rng.normal(0, 1, 500)
    starts = rng.integers(0, 520, 300)
    thresholds = rng.normal(-1, 1, 300)
    fast = _first_below(values, starts, thresholds)
    for start, threshold, got in zip(starts, thresholds, fast, strict=True):
        hits = [j for j in range(min(start, 500), 500) if values[j] < threshold]
        assert got == (hits[0] if hits else 500)


def test_levels_through_and_expiry() -> None:
    lows = [6, 4, 6, 7, 6, 5, 3.5, 6]
    candles = make([bar(low, 10) for low in lows], segments=[0, 0, 0, 0, 0, 0, 0, 1])
    swings = minor_swings(candles, SwingSide.LOW, EPS)
    found = levels(candles, swings, EPS)
    first = list(found.swings).index(next(s for s in swings if s.index == 1))
    assert int(found.through[first]) == 6  # 3.5 < 4
    assert int(found.expiry[first]) == 7
    assert found.active(first, 5) and not found.active(first, 6) and not found.active(first, 1)


def _holed_levels(hole_low: float, hole_high: float) -> tuple[object, ...]:
    # SSL 4.0 at index 1 and BSL 9.0 at index 1 of the second series; a hole before index 4.
    rows = [bar(5, 8), bar(4, 9), bar(5, 8), bar(5, 8), bar(5, 8), bar(5, 8)]
    candles = make(rows, segments=[0, 0, 0, 0, 1, 1])
    candles.hole_low[4] = hole_low
    candles.hole_high[4] = hole_high
    ssl = levels(candles, minor_swings(candles, SwingSide.LOW, EPS), EPS)
    bsl = levels(candles, minor_swings(candles, SwingSide.HIGH, EPS), EPS)
    return ssl, bsl


def test_level_survives_a_bounded_hole_that_could_not_reach_it() -> None:
    ssl, bsl = _holed_levels(4.5, 8.5)
    assert int(ssl.expiry[0]) == 6 and int(bsl.expiry[0]) == 6  # survive to the end


def test_level_expires_at_a_hole_that_might_have_reached_it_or_is_unknown() -> None:
    ssl, bsl = _holed_levels(3.9, 9.1)
    assert int(ssl.expiry[0]) == 4 and int(bsl.expiry[0]) == 4
    ssl, bsl = _holed_levels(float("nan"), float("nan"))
    assert int(ssl.expiry[0]) == 4 and int(bsl.expiry[0]) == 4


def test_mirror_swaps_hole_bounds() -> None:
    candles = make([bar(5, 8)] * 3, segments=[0, 1, 1])
    candles.hole_low[1], candles.hole_high[1] = 4.0, 9.0
    mirrored = candles.mirror()
    assert (mirrored.hole_low[1], mirrored.hole_high[1]) == (-9.0, -4.0)
    assert np.isnan(candles.head(1).hole_low).all()


# --- sweeps (R-W1 to R-W5) -------------------------------------------------------------------


def _ssl_series(after: list[tuple[float, float, float, float]]) -> list[tuple[float, ...]]:
    # Minor lows at 1 (5.0), 3 (4.0), 5 (4.5): index 3 is an intermediate SSL at 4.0,
    # confirmed at index 6 (the close of the candle confirming the minor low at 5).
    lows = [6, 5, 6, 4, 6, 4.5, 6]
    return [bar(low, 9) for low in lows] + after


def _sweeps(rows: list[tuple[float, ...]], k: int = 1) -> tuple[tuple[Any, ...], ...]:
    candles = make(rows)
    minors = minor_swings(candles, SwingSide.LOW, EPS)
    ssl = levels(candles, intermediate_swings(candles, minors, EPS), EPS)
    return sweeps(candles, ssl, EPS, k)


def test_tbs_sweep() -> None:
    found, failed = _sweeps(_ssl_series([(6.0, 6.5, 3.8, 6.2)]))
    (sweep,) = found
    assert (sweep.level, sweep.penetration_index, sweep.closeback_index) == (4.0, 7, 7)
    assert (sweep.sweep_type, sweep.low, sweep.low_index) == ("TBS", 3.8, 7)
    assert failed == ()


def test_ts_sweep_closes_back_on_the_next_candle() -> None:
    found, _ = _sweeps(_ssl_series([(5.0, 5.2, 3.9, 3.95), (3.95, 5.5, 3.7, 5.0)]))
    (sweep,) = found
    assert (sweep.sweep_type, sweep.penetration_index, sweep.closeback_index) == ("TS", 7, 8)
    assert (sweep.low, sweep.low_index) == (3.7, 8)


def test_ts_window_k_does_not_count_the_penetrating_candle() -> None:
    rows = _ssl_series([(5.0, 5.2, 3.9, 3.95), (3.95, 4.0, 3.8, 3.9), (3.9, 5.0, 3.85, 4.5)])
    found, failed = _sweeps(rows, k=1)
    assert found == () and [f.penetration_index for f in failed] == [7]
    found, failed = _sweeps(rows, k=2)
    assert [s.closeback_index for s in found] == [9] and failed == ()


def test_close_exactly_at_the_level_is_not_a_close_back() -> None:
    rows = _ssl_series([(5.0, 5.2, 3.9, 4.0 + 5e-7), (4.0, 4.2, 3.95, 4.0)])
    found, failed = _sweeps(rows)
    assert found == () and len(failed) == 1


def test_penetration_within_epsilon_is_not_a_sweep() -> None:
    found, failed = _sweeps(_ssl_series([(6.0, 6.5, 4.0 - 5e-7, 6.2)]))
    assert found == () and failed == ()


def test_ts_outcome_unknown_at_the_end_of_data_is_not_reported() -> None:
    found, failed = _sweeps(_ssl_series([(5.0, 5.2, 3.9, 3.95)]))
    assert found == () and failed == ()


def test_level_traded_through_before_its_confirmation_is_never_swept() -> None:
    # Minor lows 5 (1), 4 (3), 4.5 (8): the SSL at 4.0 is confirmed at 9, but the tied lows of
    # 3.9 at 5 and 6 (not a swing) already traded through it, so the later dip is not a sweep.
    lows = [6, 5, 6, 4, 6, 3.9, 3.9, 6, 4.5, 6]
    rows = [bar(low, 9) for low in lows] + [(6.0, 6.5, 3.5, 6.2)]
    candles = make(rows)
    minors = minor_swings(candles, SwingSide.LOW, EPS)
    (ssl,) = intermediate_swings(candles, minors, EPS)
    assert (ssl.index, ssl.confirmed_index) == (3, 9)
    found, failed = _sweeps(rows)
    assert found == () and failed == ()


def test_several_levels_taken_at_once_refer_to_the_highest() -> None:
    # Intermediate SSLs at 6 (3) and 7 (7); candle 12 trades through both.
    lows = [10, 8, 10, 6, 10, 8.5, 10, 7, 10, 9, 10, 10]
    rows = [bar(low, 12) for low in lows] + [(9.0, 9.5, 5.5, 9.2)]
    found, _ = _sweeps(rows)
    assert [(s.level, s.penetration_index) for s in found] == [(7.0, 12)]


# --- shift (R-H1, R-H2) ----------------------------------------------------------------------


def _shift_case(after: list[tuple[float, ...]]) -> object:
    rows = _ssl_series([(6.0, 6.5, 3.8, 6.2), *after])
    candles = make(rows)
    minors = minor_swings(candles, SwingSide.LOW, EPS)
    ssl = levels(candles, intermediate_swings(candles, minors, EPS), EPS)
    (sweep,), _ = sweeps(candles, ssl, EPS)
    highs = minor_swings(candles, SwingSide.HIGH, EPS)
    return find_shift(candles, highs, sweep, EPS, timeout=36)


def test_shift_on_a_swing_high_formed_after_the_sweep() -> None:
    # After the sweep (index 7): a minor high at 9 (8.0) confirmed at 10; close 8.2 at 11.
    after = [bar(6, 7), bar(6, 8), bar(6, 7.5), (7.0, 8.5, 6.8, 8.2)]
    result = _shift_case(after)
    assert result.outcome == "shift"
    assert (result.index, result.level, result.level_index) == (11, 8.0, 9)


def test_shift_invalidated_by_a_close_below_the_sweep_low() -> None:
    result = _shift_case([(6.0, 6.2, 3.5, 3.6)])
    assert (result.outcome, result.index) == ("invalidated", 8)


def test_shift_timeout_and_undecided() -> None:
    rows = _ssl_series([(6.0, 6.5, 3.8, 6.2)] + [bar(5, 6)] * 4)
    candles = make(rows)
    minors = minor_swings(candles, SwingSide.LOW, EPS)
    ssl = levels(candles, intermediate_swings(candles, minors, EPS), EPS)
    (sweep,), _ = sweeps(candles, ssl, EPS)
    highs = minor_swings(candles, SwingSide.HIGH, EPS)
    # No minor swing high exists (all highs tie), so no shift can happen.
    assert find_shift(candles, highs, sweep, EPS, timeout=2).outcome == "timeout"
    assert find_shift(candles, highs, sweep, EPS, timeout=10).outcome == "undecided"


# --- CISD (R-I1, R-I2) -----------------------------------------------------------------------


def test_cisd_level_is_the_open_of_the_first_candle_of_the_run() -> None:
    rows = [
        (10.0, 10.5, 9.8, 10.4),  # bullish
        (10.4, 10.6, 9.9, 10.0),  # bearish: run start, open 10.4
        (10.0, 10.1, 9.5, 9.6),  # bearish
        (9.6, 9.7, 9.0, 9.1),  # bearish: sweep low candle
        (9.1, 10.6, 9.05, 10.5),  # bullish: closes above 10.4
    ]
    candles = make(rows)
    directions = candle_directions(candles, EPS)
    cisd = setup_cisd_level(candles, directions, sweep_low_index=3)
    assert cisd is not None
    assert (cisd.level, cisd.run_start, cisd.run_end) == (10.4, 1, 3)
    assert first_close_above(candles, cisd.level, 3, 10, EPS) == 4


def test_doji_breaks_the_run_and_bullish_sweep_candle_is_skipped() -> None:
    rows = [
        (10.4, 10.6, 9.9, 10.0),  # bearish
        (10.0, 10.1, 9.9, 10.0),  # doji: breaks the run
        (10.0, 10.1, 9.5, 9.6),  # bearish: run start, open 10.0
        (9.6, 9.9, 9.0, 9.8),  # bullish sweep-low candle (hammer)
    ]
    candles = make(rows)
    cisd = setup_cisd_level(candles, candle_directions(candles, EPS), sweep_low_index=3)
    assert cisd is not None and (cisd.level, cisd.run_start, cisd.run_end) == (10.0, 2, 2)


def test_no_bearish_run_in_segment_gives_no_level() -> None:
    rows = [(10.4, 10.6, 9.9, 10.0), (10.0, 10.5, 9.8, 10.4)]
    candles = make(rows, segments=[0, 1])
    assert setup_cisd_level(candles, candle_directions(candles, EPS), 1) is None


def test_cisd_events_fire_once_per_run_and_mirror_gives_bearish_cisd() -> None:
    rows = [
        (10.0, 10.2, 9.5, 9.6),  # bearish run start (open 10.0)
        (9.6, 9.7, 9.2, 9.3),  # bearish
        (9.3, 9.9, 9.25, 9.8),  # bullish, below 10.0
        (9.8, 10.3, 9.7, 10.2),  # closes above 10.0: bullish CISD
        (10.2, 10.6, 10.1, 10.5),  # still above: no second event
        (10.5, 10.6, 9.0, 9.1),  # closes below 9.3 (open of the bullish run at 2): bearish CISD
    ]
    candles = make(rows)
    events = cisd_events(candles, candle_directions(candles, EPS), EPS)
    assert [(e.index, e.level, e.run_start, e.run_end) for e in events] == [(3, 10.0, 0, 1)]
    mirrored = candles.mirror()
    bearish = cisd_events(mirrored, candle_directions(mirrored, EPS), EPS)
    assert [(e.index, mirrored.price(e.level), e.run_start) for e in bearish] == [(5, 9.3, 2)]


# --- 4H bias, 1H context, ATR ---------------------------------------------------------------


def test_bias_neutral_then_bullish_then_bearish() -> None:
    rows = [
        bar(5, 6),
        bar(5, 8),  # minor high 8 (confirmed at 2)
        bar(4, 7),
        bar(3, 6),  # minor low 3 (confirmed at 4)
        bar(4, 7),
        (6.0, 9.0, 5.5, 8.5),  # close 8.5 > 8: bullish
        (8.5, 8.8, 2.5, 2.8),  # close 2.8 < 3: bearish
    ]
    candles = make(rows, bar="4h")
    changes = bias_changes(candles, EPS)
    assert [(c.index, c.bias, c.level) for c in changes] == [
        (5, Bias.BULLISH, 8.0),
        (6, Bias.BEARISH, 3.0),
    ]
    closes = candles.close_time
    assert bias_at(candles, changes, closes[4]) is Bias.NEUTRAL
    assert bias_at(candles, changes, closes[5] - pd.Timedelta(5, unit="min")) is Bias.NEUTRAL
    assert bias_at(candles, changes, closes[5]) is Bias.BULLISH
    assert bias_at(candles, changes, closes[6]) is Bias.BEARISH


def test_incomplete_candle_cannot_change_bias_and_hole_resets_it() -> None:
    rows = [bar(5, 6), bar(5, 8), bar(4, 7), (6.0, 9.0, 5.5, 8.5), (8.5, 9.5, 8.0, 9.0)]
    candles = make(rows, bar="4h", usable=[True, True, True, False, True])
    assert [(c.index, c.bias) for c in bias_changes(candles, EPS)] == [(4, Bias.BULLISH)]
    holed = make([*rows, bar(8, 9)], bar="4h", segments=[0, 0, 0, 0, 0, 1])
    changes = bias_changes(holed, EPS)
    assert [(c.index, c.bias) for c in changes] == [(3, Bias.BULLISH), (5, Bias.NEUTRAL)]
    assert math.isnan(changes[-1].level)


def test_bullish_context_candle() -> None:
    rows = [bar(5, 7), (6.0, 6.5, 4.5, 6.2), (6.2, 6.4, 4.0, 4.3), bar(4.2, 6)]
    context = bullish_context(make(rows, bar="1h"), EPS)
    assert list(context) == [False, True, False, False]
    assert not bullish_context(make(rows, bar="1h", usable=[False, True, True, True]), EPS)[1]


def test_atr_is_wilder_rma() -> None:
    rows = [(10, 11, 9, 10), (10, 12, 10, 11), (11, 11.5, 8, 9), (9, 10, 8.5, 9.5)]
    values = atr(make(rows), period=3)
    true_ranges = [2.0, 2.0, 3.5, 1.5]
    first = sum(true_ranges[:3]) / 3
    assert np.isnan(values[:2]).all()
    assert values[2] == pytest.approx(first)
    assert values[3] == pytest.approx((first * 2 + 1.5) / 3)
    assert np.isnan(atr(make(rows[:2]), period=3)).all()


# --- causality (R-Q2) -----------------------------------------------------------------------


@pytest.mark.parametrize("seed", [3, 11])
def test_detectors_are_prefix_equivalent(seed: int) -> None:
    """Events knowable by the close of candle ``cut - 1`` are identical on the prefix."""
    full = random_walk(900, seed)

    def detect(c: Any) -> dict[str, list[Any]]:
        lows = minor_swings(c, SwingSide.LOW, EPS)
        highs = minor_swings(c, SwingSide.HIGH, EPS)
        inter = intermediate_swings(c, lows, EPS)
        found, failed = sweeps(c, levels(c, inter, EPS), EPS, k=2)
        directions = candle_directions(c, EPS)
        return {
            "minor": [(s.index, s.confirmed_index) for s in lows + highs],
            "inter": [(s.index, s.confirmed_index) for s in inter],
            "sweeps": [(s.penetration_index, s.closeback_index, s.low) for s in found],
            "failed": [f.penetration_index for f in failed],
            "shift": [
                (s.closeback_index, find_shift(c, highs, s, EPS, 36))
                for s in found
            ],
            "cisd": [e.index for e in cisd_events(c, directions, EPS)],
            "bias": [(b.index, b.bias) for b in bias_changes(c, EPS)],
        }

    reference = detect(full)
    for cut in (150, 333, 600, 899):
        prefix = detect(full.head(cut))
        known = cut - 1
        assert [m for m in reference["minor"] if m[1] <= known] == [
            m for m in prefix["minor"] if m[1] <= known
        ]
        assert [m for m in reference["inter"] if m[1] <= known] == prefix["inter"]
        assert [s for s in reference["sweeps"] if s[1] <= known] == prefix["sweeps"]
        assert [f for f in reference["failed"] if f + 2 <= known] == prefix["failed"]
        assert [e for e in reference["cisd"] if e <= known] == prefix["cisd"]
        assert [b for b in reference["bias"] if b[0] <= known] == prefix["bias"]
        decided = [s for s in prefix["shift"] if s[1].index is not None]
        assert all(s in reference["shift"] for s in decided)

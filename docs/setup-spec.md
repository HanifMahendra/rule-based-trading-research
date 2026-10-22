# Mentor setup specification (rule-based backtester)

- Version: **spec v0.9 (draft)**, 2026-10-20. v0.9 pre-registers the holdout (R-V8) and fixes
  the report rules (R-RP1 to R-RP6) before any performance number was computed. v0.8 excludes February–July 2023 from the
  evaluation, adds the walk-forward windows (R-V7), makes `cancel_c = off` the default
  (owner) and adds the engine conventions (R-EN1 to R-EN5). v0.7 added the 2021–2023 data, the frozen
  evaluation periods (R-V6), the price-unit fill-through (R-E2a), the owner's defaults for the
  same-candle shift and the stop anchor, and the state-machine conventions (R-SM1 to R-SM12).
  v0.6 added the detector conventions (R-DT1 to
  R-DT9) and the price bounds of excluded slots (R-D1f), all PROVISIONAL. v0.5 recorded the owner's answers to SQ-5 to
  SQ-21, replaces Dukascopy with HistData.com (SQ-1), sets the XAUUSD tick size (SQ-27) and adds
  section 12, "Decisions for review". Earlier: v0.4 confirmed the 4H grid (SQ-2) and SQ-26; v0.3
  SQ-24/SQ-25; v0.2 SQ-1 to SQ-4 and SQ-22. Documentation only, 2026-10-22: the YQ-1 and YQ-2
  frequencies in section 11 use the in-sample scope of v0.8, and YQ-4 (break-even) and YQ-5
  (CISD before the shift) are added.
- Companion notes: `docs/mentor-notes.md` (the mentor's answers and real examples; screenshots
  in `docs/mentor-examples/`).
- Decision record: `docs/decisions/001-pivot-to-rule-based-setup.md`
- This document is the **source of truth for the rule-based code**. Code that disagrees with it
  is a defect; a change of behavior starts with a change here, approved by the owner.
- Phase: rule-based backtester, **no ML**.
- The owner's original wording (Indonesian) is kept verbatim in Appendix A.

## 0. Conventions

Every rule has an identifier (`R-…`) that code, tests and trade logs refer to. Each rule has a
status:

- **OWNER** — stated by the owner. Implemented as written.
- **PROPOSED** — used up to v0.4 for agent proposals awaiting an answer; since v0.5 none
  remain (technical ones became PROVISIONAL).
- **OPEN** — cannot be implemented until the owner answers the linked question.
- **PROVISIONAL** — a technical decision made by the implementing agent (owner's working rule
  of 2026-10-19), with its reason written here and listed in section 12 for review. The owner may
  revise it, which then changes the code. "Based on mentor examples" marks owner rules that were
  reconstructed from the mentor's charts.

Long setups are specified below. **Short setups are the exact mirror** (high ↔ low, above ↔
below, bullish ↔ bearish, SSL ↔ BSL, buy ↔ sell). (OWNER)

Framework: TTrades/ICT. (OWNER)

## 1. Scope

| Item | Value | Status |
|---|---|---|
| Instruments | XAUUSD first, then US30 | OWNER |
| Timeframes | 4H bias, 1H context, 5M execution | OWNER |
| Source | One source, used consistently for each instrument. XAUUSD: HistData.com M1 bid | OWNER |
| Sessions | All sessions. Optional later variant: high-impact US news filter | OWNER |
| Direction | Long when 4H bias is bullish, short when bearish (mirror) | OWNER |
| Positions | At most one active position per instrument | OWNER |
| Orders | Simulation only. No order is ever sent to a broker or exchange (`RULES.md`) | OWNER |

## 2. Data and time

- **R-D1 (OWNER)** Input is a 5M OHLCV CSV with columns
  `timestamp, open, high, low, close, volume`, stored under the ignored root `data/` directory.
- **R-D1a (OWNER, SQ-1, revised 2026-10-19)** XAUUSD source: **HistData.com** ASCII M1, bid
  prices, **2021-01** to the latest month available (2021–2023 added on 2026-10-20; they
  contain no conflicting minutes). It replaces Dukascopy, whose data host is
  blocked by the internet provider's DNS; the owner ruled out bypassing the block. Raw archives
  are kept unmodified under `data/raw/histdata/` with SHA256 hashes in a manifest; nothing in
  `data/` is committed.
- **R-D1b (PROVISIONAL)** HistData clock = **Europe/London wall time minus 5 hours** (UTC-5 in
  winter, UTC-4 while London is on BST), not the fixed UTC-5 ("EST without DST") stated by the
  source and assumed by the owner. Evidence from the data (2024-01 to 2026-10): (1) the daily
  break is at raw 17:00-18:00 all year, and shifts to 16:00-17:00 only in the weeks when US and
  EU daylight saving disagree; (2) the Sunday open moves the same way; (3) US payroll volatility
  (08:30 New York) sits at raw 08:30 in winter and summer, and at 07:30 on 2024-11-01, the week
  when only the EU had left summer time; (4) with fixed UTC-5, 25,782 M1 bars with price
  movement fall inside the metals calendar's daily break; with London minus 5 there are none.
- **R-D1c (PROVISIONAL)** M1 to 5M: the HistData M1 bars are validated with the loader rules
  (R-D5, on a 1-minute grid), then aggregated to 5M bars labeled by open time (open first, high
  max, low min, close last); a 5-minute slot without M1 bars stays absent (never filled). A 5M
  bar built from fewer than five M1 bars (a minute without quotes) is kept as a normal bar
  (143 of 197,570). The result is a UTC 5M CSV (`sia mentor-histdata`) that the 5M loader reads
  with `--source-timezone UTC`.
- **R-D1d (PROVISIONAL)** Re-sent minutes: since 2026-06-28 the HistData files contain minutes
  sent again out of order with different values (837 minutes up to 2026-10-16). Every row of a
  conflicting minute is dropped and the whole 5M slot containing it is excluded (460 slots), so
  no bar is built from doubtful data; the holes are unexpected gaps and make the 1H/4H candles
  around them incomplete (no signals). Distinct rows that are merely out of order are sorted
  (2 rows). Exact duplicates (60 minutes each at the EU end of summer time in 2024 and 2025) are
  removed by the loader.
- **R-D1f (PROVISIONAL)** For every excluded slot the converter writes the lowest low and the
  highest high reached by any version of its minutes to `<5M CSV>.uncertain.csv`. Detectors use
  these bounds only to decide whether a liquidity level certainly survived the hole (R-DT3);
  no bar is ever rebuilt from them. Only 48 of the 460 slots would be identical under every
  combination of versions, so rebuilding bars was rejected.
- **R-D1e (PROVISIONAL)** On the Sunday when EU summer time starts, the source clock skips raw
  19:00-19:59 (2024-03-31, 2025-03-30, 2026-03-29). With R-D1b this is a one-hour hole at
  19:00 New York; the week-opening 4H candle is then incomplete (24 of 36 bars) and gives no
  signal. The alternative reading (the source opens one hour late) was rejected because it
  would make those three Sundays the only ones opening at 19:00 New York.
- **R-D2 (OWNER)** The 1H and 4H series are resampled from the same 5M source; no other source
  is mixed in.
- **R-D3 (OWNER)** Timestamps are stored in UTC and displayed in WIB (Asia/Jakarta, UTC+7).
- **R-D4 (OWNER)** The loader validates columns, timezone, gaps and duplicates.
- **R-D5 (OWNER, confirmed 2026-10-19)** Validation details:
  - the CSV's source timezone is a required, explicit parameter (`UTC` for the converted
    HistData CSV).
    Timestamps without an offset are interpreted in it; timestamps with an offset are converted;
    mixing both fails;
  - a timestamp is the bar's **open** time; the bar closes at `open + 5 minutes`;
  - column names are matched case-insensitively; extra columns are ignored and reported;
  - exact duplicate rows are removed and reported; duplicates with different values fail;
  - timestamps must be strictly increasing on the 5-minute grid; off-grid timestamps fail;
  - OHLC consistency: `low <= min(open, close)`, `high >= max(open, close)`, all prices finite
    and positive, volume finite and non-negative; violations fail. These sanity checks compare
    raw parsed values exactly (stricter than an epsilon), unlike trading logic (R-E9);
  - gaps are **reported, never filled** (no forward fill or backfill). The report separates
    gaps expected from the market calendar (weekend, daily break, modeled holidays) from
    unexpected gaps;
  - flat zero-volume bars (`open = high = low = close`, volume 0) inside open sessions are
    counted and reported, not removed.
- **R-D5a (OWNER, SQ-24)** Bars that open while the market calendar is closed:
  - a flat zero-volume bar (filler, as some exports produce) is dropped, and the number dropped
    is reported;
  - any other bar (price movement or volume) fails the load with a clear message: it indicates
    that the calendar assumptions do not match the source. There is no option to keep or drop
    such bars.
- **R-D6 (OWNER)** Volume is tick volume for CFD/FX and is never a required feature.
- **R-D7 (OWNER, SQ-2)** 1H/4H candles follow the TradingView forex/metals grid: candles are
  aligned to a session anchor of **17:00 America/New_York** in New York wall-clock time (so the
  grid moves with US daylight saving time). The anchor time and timezone are parameters.
- **R-D7a (OWNER, SQ-2)** Verification step: the owner supplies OHLC values of several 4H
  candles from TradingView; a comparison tool reports, per candle, the matching resampled
  candle and the OHLC differences. TradingView's XAUUSD feed is not HistData, so prices may
  differ slightly; the check is mainly about candle boundaries.
- **R-D7b (OWNER, SQ-2, confirmed 2026-10-19)** The owner verified the grid manually in
  TradingView (XAUUSD OANDA 4H, chart timezone UTC+7). Observed candle open times: Friday
  2026-03-06 01:00 WIB (EST); Monday 2026-03-09 04:00 WIB (EDT, probably the first candle of
  that week, O = H); Monday 2025-11-03 09:00 WIB (EST). All match the 17:00 America/New_York
  anchor and are automated tests. The OHLC comparison of R-D7a is no longer required.
- **R-D7c (OWNER)** The first candle of each week is labeled at its grid point (for example
  04:00 WIB in EDT) although data starts at the market open. The part of a candle that falls in
  calendar-closed time is an expected gap, so the week-opening candle is not automatically
  incomplete (tested).
- **R-D8 (OWNER, SQ-3)** A 1H/4H candle is **complete** when it contains every 5M bar that the
  market calendar (`metals_calendar`) expects inside it. An incomplete candle is flagged and
  must never produce a signal. Expected closures (weekend, daily break, modeled holidays) do not
  make a candle incomplete. Candles are only built from existing bars; a bucket in which the
  calendar expects bars but none exist is reported as missing, never fabricated.
- **R-D9 (PROVISIONAL)** A resampled candle closes at `open_time + period` in UTC; that instant
  is when it becomes visible (R-T3), even if the market closed earlier inside it.

## 3. Time and knowability (anti look-ahead)

- **R-T1 (OWNER)** Signals use only candles that have closed. No look-ahead.
- **R-T2 (OWNER, adopted in SQ-11)** Every detected object carries two times: `anchor_time`
  (the candle the pattern refers to, as drawn on a chart) and `confirmed_at` (the close time at
  which it became knowable). Logic at 5M candle `t` may use an object only if
  `confirmed_at <= close(t)`.
- **R-T3 (OWNER, adopted in SQ-7)** A 1H or 4H candle is visible to 5M logic only after it has
  closed, that is at the close of the last 5M candle inside it.

## 4. Definitions

All price comparisons use `eps` = `price_epsilon` (R-E9).

- **R-C1 (OWNER, SQ-12)** Bullish candle: `close - open > eps`. Bearish candle:
  `open - close > eps`. Doji: `|close - open| <= eps`.
- **R-C2 (OWNER, SQ-12)** A doji breaks a bearish (or bullish) run. Variant
  `doji_rule = body_10pct` (PROVISIONAL): a candle whose body is at most 10% of its range is a
  doji.
- **R-S1 (OWNER) Minor swing** (short-term): a 3-candle pattern in which the middle candle has
  the highest high (swing high) or the lowest low (swing low). It is confirmed only after the
  right-hand candle has closed: `confirmed_at = close(right candle)`.
- **R-S2 (OWNER, SQ-5)** Strict on both sides, with epsilon: a swing high needs
  `high[i] > high[i-1] + eps` and `high[i] > high[i+1] + eps` (mirror for lows). Equal highs or
  lows are not swings. Future variant, not implemented: equal highs/lows as liquidity.
- **R-S3 (OWNER) Intermediate swing**: a minor swing high that is higher than the minor swing
  high immediately before it and the one immediately after it (mirror for lows). Used for
  liquidity levels.
- **R-S4 (PROVISIONAL)** An intermediate swing is confirmed when the next minor swing of the
  same kind is confirmed: `confirmed_at = confirmed_at(next minor swing)`. Reason: whether it is
  higher than the next one cannot be known earlier.

### Detector conventions (PROVISIONAL)

- **R-DT1** An unexpected data hole (a gap with missing bars while the calendar is open) splits
  the series into segments. No pattern spans two segments: pivots, intermediate swings (their
  three minor swings), bearish runs for the CISD, the TS close-back window, the shift search and
  the bias. Weekends and the daily break are expected closures and do not split. Reason: candles
  across a hole are not consecutive, and what happened inside it is unknown.
- **R-DT2** Short setups are the long logic applied to mirrored candles (prices negated, highs
  and lows swapped, hole bounds swapped). One code path for both directions; tests check the
  symmetry.
- **R-DT3** A liquidity level is active at candle `t` when it is confirmed by `t`, no candle after
  its anchor has traded through it (`low < level - eps` for SSL) up to `t`, and it has not
  expired. It expires at the first hole after its anchor, unless the hole's price bounds
  (R-D1f) show that the missing bars could not have traded through it; holes without bounds
  (outages, holidays) always expire it. A level traded through before its confirmation is never
  active. Sweptness is computed once per level (first trade-through index) and only compared with
  `t`, which keeps it causal.
- **R-DT4** A sweep at candle `t` refers to the highest SSL that `t` trades through first (the
  nearest below price); every level `t` trades through is consumed. The level must be confirmed
  by the close of `t - 1`. A TS whose close-back window runs past the end of the data is
  undecided (neither a sweep nor a failure); a TS without close-back is recorded as failed.
- **R-DT5** The shift search starts at the close-back candle (a single candle may sweep and
  shift) and covers `shift_timeout` further candles. On each candle the invalidation (close below
  `sweep_low`) is checked before the shift. `sweep_low` is fixed when the sweep completes; a
  later wick below it without a close below does not move it.
- **R-DT6** An incomplete 4H candle neither forms swings nor changes the bias. A 4H data hole
  resets the bias to neutral and forgets the swing levels. A candle that would break both ways
  keeps the state.
- **R-DT7** ATR is Wilder's RMA of the true range (TradingView `ta.atr`): seeded with the mean
  of the first 14 true ranges; the first true range is `high - low`.
- **R-DT8** The setup CISD is confirmed by the first close above `cisd_level` from the
  sweep-low candle on (that candle itself may confirm), within the shift window. Generic CISD
  events (cancellation rule c, mirrored): for each completed run, the first later close beyond
  the open of its first candle; each run fires once; the reference is the latest completed run.
- **R-DT9** The 1H context needs the context candle and its predecessor to be complete and
  adjacent (one segment).

## 5. Setup steps (long)

### Step 1 — Bias (4H)

- **R-B1 (OWNER)** Bias is bullish if the last 4H structure break was upward: a 4H candle
  **closed** above the last 4H swing high. Long setups are searched only while bias is bullish.
- **R-B2 (OWNER, SQ-6)** Swings are **minor** 4H swings (variant later: intermediate). The bias
  is **neutral** until the first break. It turns bullish on a 4H close above the last confirmed
  minor swing high (`close > level + eps`) and stays bullish until a 4H close below the last
  confirmed minor swing low (`close < level - eps`); mirror for bearish. The bias visible at a 5M
  candle is the state after the last 4H candle that has closed (R-T3).

### Step 2 — Context (1H), variant on/off

- **R-X1 (OWNER)** A 1H candle sweeps the previous 1H candle's low and then closes back above
  it. Variant switch `context_1h ∈ {on, off}`.
- **R-X2 (OWNER, SQ-7, based on mentor examples)** The 1H candle that **contains the 5M
  penetrating candle** of the sweep must satisfy R-X1 (`low < previous low - eps` and
  `close > previous low + eps`). It is known when that 1H candle closes (R-T3); the order may
  only be placed afterwards. The context expires if the order has not been placed within
  `context_valid_h` further 1H candles (default 2, PROVISIONAL).

### Step 3 — Liquidity

- **R-L1 (OWNER)** SSL = an intermediate swing low below price. BSL = an intermediate swing high
  or the external range high above price (target candidates).
- **R-L2 (OWNER, SQ-8, based on mentor examples)** SSL and BSL are **unswept 5M intermediate
  swings**. The SSL of a sweep is the nearest unswept one below price. TP = the nearest unswept
  BSL above entry; if it does not meet `min_rr`, the setup is rejected (no skipping to the next
  BSL). "External range high" v1 = the nearest unswept **1H** intermediate swing high, selected
  by the variant `tp_source ∈ {5m, 1h}` (default `5m`).

### Step 4 — Sweep (5M)

- **R-W1 (OWNER) TS**: a wick trades below SSL and a candle closes back above SSL within at most
  `k` candles (default `k = 1`).
- **R-W2 (OWNER) TBS**: the candle that trades below SSL itself closes (body) back above SSL.
- **R-W3 (OWNER)** Store `sweep_low` = the lowest low during the sweep.
- **R-W4 (OWNER, SQ-9, SQ-10)** Disjoint detection, strict with epsilon. Penetration:
  `low < SSL - eps`. Close-back: `close > SSL + eps`. TBS = the penetrating candle closes back.
  TS = the penetrating candle closes at or below `SSL + eps` and one of the **next** `k`
  candles closes back (`k` does not count the penetrating candle). Each sweep records
  `sweep_type ∈ {TBS, TS}`.
- **R-W5 (OWNER, SQ-9)** Compared variants: `sweep_variant ∈ {TBS_only, ANY}`, because the
  mentor says a wick sweep stays valid and TBS is stronger. Reports split `ANY` by
  `sweep_type`.

### Step 5 — Shift

- **R-H1 (OWNER)** After the sweep, a candle closes above the last **minor** swing high.
- **R-H2 (OWNER, SQ-11, based on mentor examples; corrects the earlier proposal)** After the
  sweep, at each closed 5M candle, the shift level is the last minor swing high that is already
  confirmed (`confirmed_at <= close` of that candle); shift = `close > level + eps`. This covers
  swing highs formed after the sweep (US30, 2026-09-29) and before the sweep low (XAUUSD,
  2026-09-30). `shift_timeout` = 36 5M candles (PROVISIONAL). A close below `sweep_low` before
  the shift ends the setup.

### Step 6 — CISD

- **R-I1 (OWNER)** A candle closes above the **open** of the last run of consecutive bearish
  candles. A doji breaks the run. That open is `cisd_level`. A wick alone never confirms.
- **R-I2 (OWNER, SQ-12)** `cisd_level` = the open of the **first** candle of the bearish run
  (TTrades definition). The run is the last one ending at or before the candle that formed
  `sweep_low`. Shift and CISD may come in either order, or on the same candle; the order is
  placed at the close of the candle on which **all** conditions hold.

### Step 7 — Order

- **R-O1 (OWNER)** Buy limit at `cisd_level`.
- **R-O2 (OWNER)** `SL = sweep_low − buffer`. `buffer` is a parameter, default 0; variants
  `0.1–0.25 × ATR`.
- **R-O3 (OWNER)** `TP` = the nearest unswept BSL above entry (R-L2).
- **R-O4 (OWNER, SQ-14)** Reject the setup if the R:R **after costs** is below `min_rr`.
  Proposal for the formula (PROVISIONAL): `(TP − entry − cost) / (entry − SL + cost)`, with
  `cost = spread + commission` in price units.
- **R-O5 (PROVISIONAL)** The order is placed at the close of the candle that completes all steps
  and can fill from the next candle on.
- **R-O6 (OWNER, SQ-14)** ATR = ATR(14) on 5M candles, for the buffer variants.

### Step 8 — Cancellation before fill

Checked per candle in this order (OWNER):

| Code | Condition |
|---|---|
| a | Price touches TP before the order fills |
| b | A candle closes below `sweep_low` |
| c | A new bearish CISD appears |
| d | The 4H bias turns bearish |
| e | Timeout: the order has been pending more than `N` candles (parameter) |

- **R-K1 (OWNER)** Variant switch `cancel_a ∈ {on, off}`.
- **R-K2 (OWNER, SQ-15, SQ-16)** Conditions a and e can act within a candle; b, c and d are
  known only at the candle's close. Within a candle, a fill (`low ≤ limit`) takes effect before
  b/c/d of that same candle. If the same candle touches both the limit and TP, TP is assumed
  first: with `cancel_a = on` the order is cancelled; with `off` it fills, and TP cannot be
  taken in that candle. A bearish CISD is the mirror of R-I1 and counts only if confirmed after
  the order was placed.
- **R-K3 (OWNER, SQ-17)** `timeout_n` = 48 5M candles by default (PROVISIONAL value), part of the
  walk-forward grid.

### Step 9 — Management

- **R-M1 (OWNER)** Move SL to entry (break-even) after the first structure break in the
  direction of the position. Variant: after +1R.
- **R-M2 (OWNER)** Exit at TP or SL.
- **R-M3 (OWNER, SQ-18)** The structure break is a 5M close above the last confirmed minor swing
  high, confirmed after the fill; the moved SL is effective from the next candle.

### State-machine conventions

- **R-SM1 (PROVISIONAL)** The bias must be bullish at the close of the close-back candle and
  again at the close of the placement candle (`bias_not_aligned`, `bias_changed`).
- **R-SM2 (PROVISIONAL)** From the close-back to the placement candle the sweep must stay
  valid: a close below the **initial** `sweep_low` ends it (`invalidated`), and so does a data
  hole (`segment_end`).
- **R-SM3 (PROVISIONAL)** The order is placed at the close of the latest of: the shift candle,
  the CISD-confirming candle and, with `context_1h = on`, the last 5M candle of the context 1H
  candle. The context expires when that close is later than the 1H close plus
  `context_valid_h` hours (`context_expired`).
- **R-SM4 (OWNER default 2026-10-20, until Yakitori answers YQ-2)** Stop anchor: the **lowest
  low** from the penetrating candle to the placement candle (a wick below the sweep low before
  the order widens the stop); variant `sl_anchor = sweep_low`. Invalidation always uses the
  initial `sweep_low`.
- **R-SM5 (PROVISIONAL)** TP from `tp_source = 1h`: the nearest 1H intermediate swing high that
  is active at the last closed 1H candle and has not been traded through by the 5M candles since
  that close.
- **R-SM6 (PROVISIONAL)** Rejections at placement: `invalid_risk` (entry not above the stop),
  `no_atr` (buffer requested before ATR exists), `no_target`, `rr_below_min` (R-O4, after
  costs). A setup whose decision falls after the end of the data is `undecided`.
- **R-SM7 (PROVISIONAL)** Order phase, per candle after placement: a data hole cancels
  (`data_hole`); with `cancel_a = on` a TP touch cancels, even when the limit is touched on the
  same candle (R-K2); otherwise a touch of the limit fills; then, at the close, b (close below
  the initial `sweep_low`), c (opposite CISD, per `cancel_c`) and d (4H bias bearish) in this
  order; e cancels at the close of the `timeout_n`-th candle after placement. Note: for a buy
  limit above the sweep low, rule b can only act when `fill_through_price > 0`, because a close
  below the sweep low means the limit was touched first.
- **R-SM8 (PROVISIONAL)** On the fill candle the stop can be hit (the order of the fill and the
  low is unknown, so the conservative case is taken); the target cannot.
- **R-SM9 (PROVISIONAL)** Break-even by structure: a close above the most recent minor swing
  high confirmed at or after the fill candle's close; by +1R: a high at or above `entry + 1R` on
  a candle after the fill candle. Effective from the next candle (R-M3).
- **R-SM10 (PROVISIONAL)** An open position across a data hole: if the hole's bounds are unknown
  or could reach the stop, the trade exits at the stop (or at the next open if worse), noted
  `data_hole`; a target is never taken inside a hole. Gap opens follow R-E7.
- **R-SM11 (OWNER, 2026-10-20)** Rule c is a hypothesis, not a rule of the mentor, and the
  data shows that it contradicts the pullback entry: default **`cancel_c = off`**; `any` (every
  opposite CISD event, R-DT8, confirmed after placement) is run as the comparison variant.
  Evidence (in sample 2021-01 to 2025-02-11 with the earlier default `any`): rule c cancelled 251
  of 584 placed orders, more than were filled (228); without it 162 of those 251 would have
  filled, because a pullback to the CISD line almost always prints such an event first. YQ-3
  stays open with Yakitori.
- **R-SM12 (PROVISIONAL)** Results per trade: 1R = `entry − stop` at placement; gross R =
  `(exit − entry) / 1R`; cost R = `(spread + commission) / 1R`; net R = gross R − cost R (R-P4).
  Each placed setup is simulated on its own; the one-position rule (R-E8) is the engine's.

### Engine conventions (PROVISIONAL)

- **R-EN1** Placed setups of both sides are taken in order of their placement candle, then the
  earlier penetration, then long before short. A setup placed while an order or position
  occupies the instrument, including on the candle where it ends, is `skipped_busy` (R-E8).
- **R-EN2** The holdout is never built or simulated unless the owner's approval text is passed
  explicitly (`sia mentor-backtest --include-holdout "<approval>"`); the text is stored with
  the run and in the experiment log. With an approval text, `run_backtest` itself refuses any
  parameter set that is not pre-registered (R-V8, loaded with the periods from the config)
  before building a setup, so a direct call is refused like the CLI (2026-10-22).
- **R-EN3** Each run writes a new directory `artifacts/mentor/runs/<UTC time>-<params id>/`
  with `setups.csv` (every setup: period, status, reason, times in UTC and WIB, prices,
  results) and `run.json` (parameters, SHA256 of the 5M CSV, the slot bounds and the config,
  the git commit and whether the working tree differed, counts per period), and appends the same
  summary to `artifacts/experiments/log.jsonl`. Every run is one trial (R-V2).
- **R-EN4** Variant grids are predeclared in `configs/mentor/xauusd.toml`: `mandatory` (48 runs:
  `sweep_variant`, `context_1h`, `cancel_a`, `cancel_c`, spread 0.20/0.30/0.50) and
  `walk_forward` (81 combinations: `timeout_n` 24/48/96, `shift_timeout` 24/36/48,
  `context_valid_h` 1/2/3, `min_rr` 1.5/2.0/3.0), tuned on each training window.
- **R-EN5** Setups in the excluded and problem periods are simulated and labeled but never
  pooled with the in-sample results. The one-position chain runs through them; with the holdout
  hidden it skips the holdout, so the problem period starts with a free instrument.

### Step 10 — Sessions

- **R-N1 (OWNER)** All sessions. A high-impact US news filter is a later optional variant.

## 6. Execution assumptions (conservative)

- **R-E1 (OWNER)** Signals come only from closed candles.
- **R-E2 (OWNER)** A buy limit fills if the candle's `low ≤ limit price`.
- **R-E2a (OWNER, SQ-25, revised 2026-10-20)** Fill strictness is a parameter separate from
  the epsilon, in **price units**: `fill_through_price ∈ {0, 0.01}` (0 = touch fills; 0.01 =
  the effective quote step of XAUUSD). A buy limit fills when `low ≤ limit − fill_through_price`
  (within epsilon); a sell limit when `high ≥ limit + fill_through_price`. It applies to entry
  limits and, per SQ-26, to take-profit exits (a long position's TP is a sell limit).
- **R-E3 (OWNER)** If SL and TP are both touched in the same candle, SL is assumed first.
- **R-E11 (OWNER, SQ-26)** The SL is a stop order: it triggers as soon as price touches it
  (within epsilon), with no trade-through requirement (conservative). Its fill price includes
  `sl_slippage_ticks` of adverse slippage, default 0, reserved for later variants. Measuring
  slippage in ticks is an agent choice the owner may change.
- **R-E4 (OWNER)** Cost per trade = spread + commission, parameters per instrument.
- **R-E5 (OWNER)** One active position per instrument.
- **R-E6 (OWNER, SQ-13)** The fill price is the limit price, even if the candle opens below it
  (no price improvement). Costs are deducted from the result; they do not move the fill trigger.
- **R-E7 (OWNER, SQ-20)** If a candle opens beyond SL (gap, for example after a weekend), the
  exit is at that open (worse than SL). If it opens beyond TP, the exit is at TP (no
  improvement). Swap/financing is not modeled in this phase and is reported as a limitation.
- **R-E9 (OWNER)** Prices are float64. Every price comparison in trading logic (fill, SL, TP,
  sweep, close-back, structure breaks) uses an epsilon tolerance, never exact equality.
  Epsilon = `1e-6` in price units (SQ-25); it only absorbs float noise and must stay below half
  a tick.
- **R-E10 (OWNER, SQ-25, SQ-27)** `tick_size` is a parameter per instrument. XAUUSD (HistData):
  **0.001**, derived from the data: all 8,031,288 OHLC values of 2021-01 to 2026-10-16 are
  multiples of 0.001 and the smallest difference between distinct prices is 0.001. Most prices
  end in 5 or 8 in the third decimal, so the effective quote step is often 0.01; the
  fill-through variant is therefore set in price units (R-E2a).
- **R-E8 (OWNER, SQ-19)** While a setup has a pending order or an open position, new setups
  on the same instrument are not taken; they are logged as `skipped_busy`.

## 7. Parameters and variants

| Parameter | Meaning | Default | Variants | Status |
|---|---|---|---|---|
| `sweep_variant` | Allowed sweep types | — | `TBS_only`, `ANY` | OWNER |
| `k` | TS close-back window (candles after the penetrating one) | 1 | — | OWNER |
| `context_1h` | 1H context filter | — | on, off | OWNER |
| `context_valid_h` | 1H candles after the context candle to place the order | 2 | grid | PROVISIONAL |
| `tp_source` | Swing timeframe of the TP | `5m` | `1h` | OWNER |
| `shift_timeout` | 5M candles after the sweep to find the shift | 36 | grid | PROVISIONAL |
| `doji_rule` | Doji definition | `abs_body <= eps` | `body_10pct` | OWNER / PROVISIONAL |
| `cancel_a` | Cancel on TP touch before fill | — | on, off | OWNER |
| `buffer` | SL buffer below `sweep_low` | 0 | 0.1–0.25 × ATR(14, 5M) | OWNER |
| `min_rr` | Minimum R:R after costs | 1.5 (placeholder) | grid | OWNER (SQ-21) |
| `timeout_n` | Pending-order timeout (5M candles) | 48 | grid | PROVISIONAL |
| `breakeven` | BE trigger | structure | +1R | OWNER |
| `spread` | Cost per trade, XAUUSD (price units) | 0.30 (placeholder) | 0.20, 0.50 (sensitivity, mandatory) | OWNER (SQ-21) |
| `commission` | Cost per trade, XAUUSD | 0 (placeholder) | — | OWNER (SQ-21) |
| `fill_through_price` | Price units beyond an entry or TP limit needed to fill | 0 (touch) | 0.01 | OWNER |
| `sl_anchor` | Low under which the stop sits | lowest low until the order | sweep low | OWNER (default until Yakitori answers) |
| `cancel_c` | Cancellation rule c (opposite CISD) | `off` | `any` | OWNER (YQ-3 open) |
| `sl_slippage_ticks` | Adverse slippage on SL stop fills | 0 | later | OWNER (unit: agent) |
| `tick_size` | Price increment, per instrument | 0.001 (XAUUSD, HistData) | — | OWNER (SQ-27) |
| `price_epsilon` | Float comparison tolerance (price units) | 1e-6 | — | OWNER |

The mandatory comparisons (section 8) span `sweep_variant × context_1h × cancel_a` = 8
configurations, each with the spread sensitivity {0.20, 0.30, 0.50}. Every configuration that
is run counts as a trial (section 9).

## 8. Output

- **R-P1 (OWNER) Trade log** per setup: setup time, variant, entry, SL, TP, result in R, and the
  cancellation reason if cancelled.
- **R-P2 (PROVISIONAL)** Additional log fields: setup id, direction, SSL/BSL levels, `sweep_low`,
  `cisd_level`, the times of sweep, shift, CISD, order, fill, BE move and exit (UTC and WIB),
  planned R:R, gross R, cost in R, net R, exit type (`TP`, `SL`, `BE`). Trade logs are written
  under the ignored `artifacts/` directory and never overwrite an existing file.
- **R-P3 (OWNER) Metrics, all after costs:** number of trades, win rate, average R, expectancy
  (R), profit factor, maximum drawdown (R), break-even win rate `= 1 / (1 + R:R)`.
- **R-P4 (PROVISIONAL) Metric conventions:**
  - 1R = the initial risk `entry − SL` at placement (unchanged by a BE move);
  - `cost_R = (spread + commission) / (entry − SL)`, both in price units;
    `net_R = gross_R − cost_R`;
  - a win is `net_R > 0`; a BE exit (net slightly negative) is reported as its own category;
  - expectancy = mean `net_R` (this equals "average R"; both are reported, with average win R
    and average loss R as well);
  - profit factor = sum of positive `net_R` / |sum of negative `net_R`|;
  - maximum drawdown = the largest peak-to-trough fall of cumulative `net_R` in exit order;
  - break-even win rate uses the realized payoff `R:R = avg win R / |avg loss R|`.
- **R-P5 (OWNER) Mandatory comparisons:** `TBS_only` vs `ANY` (with `ANY` split by
  `sweep_type`); 1H context on vs off; cancel rule (a) on vs off; spread sensitivity
  {0.20, 0.30, 0.50} (SQ-21).
- **R-P6 (OWNER)** A short Markdown report under `reports/`.

## 9. Validation

- **R-V1 (OWNER)** Split the data into in-sample and holdout. The holdout is not touched during
  tuning. Then walk-forward.
- **R-V2 (OWNER)** Record the number of variants tried (multiple-testing risk).
- **R-V3 (OWNER, SQ-4)** Holdout = the **last 25%** of the data, untouched during development
  and tuning. Walk-forward on the remaining data: **6-month train, 2-month test, rolling**.
- **R-V3a (PROVISIONAL)** The holdout boundary is computed once from the full dataset and frozen
  in configuration before the first run. The code refuses to evaluate the holdout without an
  explicit flag, and each holdout evaluation is recorded in the experiment log
  (`artifacts/experiments/log.jsonl`). The walk-forward parameter grid and the selection
  criterion on each training window are predeclared (proposal: expectancy in R with a minimum
  trade count).
- **R-V3b (OWNER, confirmed 2026-10-19)** "25%" is measured in time, not in bars.
- **R-V6 (OWNER, 2026-10-20, replaces the earlier whole-data split)** Frozen in
  `configs/mentor/xauusd.toml` before the first run (the loader refuses a boundary that drifts
  from the rule):
  - evaluation range: 2021-01-01 to 2026-06-27 inclusive (end 2026-06-28 00:00 UTC exclusive),
    the clean data before the re-sent minutes;
  - holdout: the last 25% of that range by time, from **2025-02-12 00:00 UTC** (501 of 2,004
    days); in-sample: 2021-01-01 to 2025-02-11;
  - "problem data period": 2026-06-28 to the end of the data, in neither in-sample nor holdout,
    reported separately;
  - **excluded (owner, 2026-10-20): 2023-02-01 to 2023-07-31**, treated like the problem
    period (in neither in-sample nor walk-forward; reported separately). The HistData 2023 file
    misses 25.8% of the open 5M bars there, about four whole hours per day, concentrated in the
    London and New York hours: 41–50% of every UTC hour from 10:00 to 20:00 and of 22:00–23:59
    is missing, against 0.8% of 00:00–08:00. The sample would lean toward the Asian session.
    The three one-hour holes of January 2023 stay in sample. The holdout boundary is unchanged;
  - a setup belongs to the period of its order placement time (PROVISIONAL).
  Reason: no backtest had run yet, so the boundary could still be moved without contaminating
  the holdout.
- **R-V7 (OWNER rule, PROVISIONAL details)** Walk-forward windows are built inside each clean
  in-sample block separately (2021-01-01 to 2023-01-31 and 2023-08-01 to 2025-02-11): train 6
  months, test 2 months, step 2 months, complete windows only, so a window never spans the
  excluded range and the two sides are never joined into one series. This gives 9 + 6 = 15
  windows; the unused tails are January 2023 and 2025-02-01 to 2025-02-11.
- **R-V8 (OWNER, 2026-10-20) Holdout pre-registration**, written before any in-sample
  performance number was computed. The holdout will only evaluate these four configurations,
  with exactly these parameters: `cancel_a = on`, `cancel_c = off`, `spread = 0.30`, every other
  parameter at its spec v0.8 default, and `sweep_variant × context_1h`:

  | `sweep_variant` | `context_1h` | params id |
  |---|---|---|
  | ANY | on | `d6b2f7e9eb7f` |
  | ANY | off | `cd8e10ef5830` |
  | TBS_only | on | `9be589245a3a` |
  | TBS_only | off | `0cf33d60a374` |

  No other configuration may be evaluated on the holdout: no tuned parameters, no grid, no
  walk-forward selection. The list is in `configs/mentor/xauusd.toml`
  (`[holdout_preregistration]`) and in the experiment log (`kind = holdout_preregistration`).
  `sia mentor-backtest --include-holdout` refuses any other parameter set before reading data,
  even with an approval text (tested). A params id changes when any parameter or default
  changes, so a later change of defaults also blocks the holdout until re-registered by the
  owner.
- **R-V4 (OWNER, `RULES.md` rule 17)** No result is called edge unless it passes the edge gate.
- **R-V5 (OWNER, SQ-22)** Reports are in R. The edge comparison is a **random-entry baseline
  with identical exit rules** (same SL, TP, BE and cancellation logic). Until the owner makes a
  final decision on how rule 17 applies, every report states that it is **not an edge-gate
  evaluation**.

### Report rules (owner plan of 2026-10-20; details PROVISIONAL)

Fixed before any in-sample performance number was computed.

- **R-RP1** Metrics (R-P3, R-P4) use exited trades only (TP, SL, BE), after costs, in exit order
  for the drawdown. The expectancy carries a 95% percentile bootstrap interval over trades
  (10,000 resamples, fixed seed 20261020), which assumes independent trades; every metric is
  shown with its number of trades.
- **R-RP2 (OWNER)** Main result: the four pre-registered configurations (R-V8), fixed, without
  tuning, in sample. `ANY` is also split by sweep type; every configuration by side.
- **R-RP3 (OWNER)** Secondary walk-forward analysis for the same four configurations only: on each
  training window (R-V7) the `walk_forward` combination (81) with the highest expectancy among
  those with at least 20 exited trades is chosen (ties: earlier in the grid order) and scored on
  the following test window; the fixed configuration is scored on the same test windows. A setup
  belongs to a window by its order placement time.
- **R-RP4 (OWNER design, PROVISIONAL details)** Random-entry baselines, 200 seeds per real
  in-sample order: same side, same geometry (entry offset from the placement close, stop, target
  and invalidation distances), at a random in-sample candle (never the excluded range), simulated
  with the same lifecycle and costs. Baseline 1: only candles where the 4H bias points in the
  order's direction. Baseline 2 (owner): any candle, with rule d switched off because it is
  itself a bias filter. Random orders are simulated independently. Reported: the real
  expectancy and R per order against the baseline distributions (median, p5, p95, percentile).
- **R-RP5 (OWNER)** The 48-run mandatory grid is a descriptive comparison, never a selection.
- **R-RP6 (OWNER)** The report states that it is not an edge-gate evaluation (rule 17), states
  the total number of trials (mentor backtest runs in the experiment log and distinct parameter
  sets), reports the excluded and problem periods separately, and never builds the holdout.
  Markdown in `reports/` (committed); the full numbers as JSON under `artifacts/`.

## 10. Testing

- **R-Q1 (OWNER)** Unit tests for every detector (swing, sweep TS/TBS, shift, CISD) on small
  synthetic candle data.
- **R-Q2 (PROVISIONAL)** Future-mutation tests (changing candles after `confirmed_at` never changes
  an earlier event) and prefix-equivalence tests for every detector, as the project requires
  for temporal code.
- **R-Q3 (OWNER, deferred)** Regression fixture from a real US30 trade by the mentor on
  2026-09-29: sweep around 15:00–15:30 WIB (08:00–08:30 UTC), entry at the CISD, target reached
  around 18:00 WIB (11:00 UTC). Deferred until US30 data exists (SQ-23).
- **R-Q4 (OWNER)** Validate the detectors on real data: check that they find patterns similar to
  the mentor's examples (`docs/mentor-notes.md`). Seeded in-sample samples with charts and a
  review template for the mentor: `sia mentor-samples` (precision per sample). Recall: `sia
  mentor-recall-week` draws one complete in-sample week with a seed (every 5M slot the
  calendar opens has a bar; weeks holding a sampled setup are skipped) and writes plain 5M
  charts without detector marks; the mentor marks every setup there first, before seeing any
  sample. A marked setup counts as detected when the full export of that week has a sweep of
  the same side whose penetration candle opens within 15 minutes of the mentor's sweep time
  (PROVISIONAL, fixed before any answer). The form also asks for the mentor's Shift candle and
  CISD close candle (all times are 5M candle open times in WIB), so the evaluation reports the
  mentor's own CISD/Shift order with the YQ-5 definition (before / same candle / after;
  locked 2026-10-23, before the form was sent).
- **R-Q5 (OWNER, 2026-10-23) Evaluation of the mentor's forms**: `sia mentor-evaluate --review
  SET_DIR FORM ... --recall WEEK_DIR FORM --detections CSV --config CONFIG --output-dir DIR`
  writes a new directory with `evaluation.json` and `evaluation.md`, format
  `mentor-evaluation/1`. Only counts and proportions; no outcome, R or expectancy.
  - Forms are read by their fixed table headers; a verdict other than `valid`, `tidak valid`
    or empty, review rows that differ from `samples.csv`, a recall time that is not a 5M
    candle open, a sweep outside the week, or a week reaching the holdout stop the command.
  - `format`; `inputs` (SHA256 of the forms, the detector export and the config).
  - `precision`: one entry per set with `set`, `seed`, `filters`, `n`, `valid`, `invalid`,
    `unanswered`, `precision` (`value` = valid / (valid + invalid), `ci95` Wilson),
    `wrong_parts` (counts of `sweep`, `shift`, `cisd`, `bias_4h`, `context_1h`, `other` from
    the "Bagian yang salah" text of invalid samples) and `samples` (per sample: verdict, parts,
    reason).
  - `recall` (or null): `week`, `tolerance_minutes` (15), `marked`, `detected`, `recall`
    (`value`, `ci95` Wilson), `by_entry` (marked and detected per "Akan entry?" answer),
    `detector_setups_in_week` (bias-aligned sweeps of the export with a shift and a confirmed
    CISD), `detector_setups_not_marked` (those without a mentor setup of the same side within
    15 minutes), `cisd_shift_order` (`before`, `same`, `after`, `unknown`, YQ-5 definition on
    the mentor's own times) and `setups` (per marked setup: times in UTC, the nearest matching
    sweep or null, the order). Shift and CISD times earlier than the sweep candle are read as
    the next WIB day.

## 11. Open questions for the owner

Answered (all 2026-10-19):

- **SQ-1** HistData.com M1 bid replaces Dukascopy (R-D1a). The US30 source is still open.
- **SQ-2** Confirmed: TradingView forex/metals grid, 17:00 America/New_York (R-D7 to R-D7c);
  also confirmed on the real HistData candles.
- **SQ-3** Incomplete candles are flagged and never produce signals (R-D8).
- **SQ-4** Holdout = last 25% by time; walk-forward 6-month train, 2-month test (R-V3).
- **SQ-5** to **SQ-21**: see R-S2, R-B2, R-X2, R-L2, R-W4, R-W5, R-H2, R-I2, R-E6, R-O4,
  R-O6, R-K2, R-K3, R-M3, R-E8, R-E7 and section 7 (placeholders for `min_rr`, `spread`,
  `commission` with mandatory spread sensitivity).
- **SQ-22** Partly: reports in R plus a random-entry baseline with identical exit rules (R-V5).
  Still open: the final form of the rule 17 gate for this setup.
- **SQ-23** Deferred. The mentor's US30 levels (FOREX.com): sweep low about 51,385, entry
  51,420.2, SL 51,385.3 moved to 51,388.3, TP 51,524.7.
- **SQ-24** to **SQ-27**: see R-D5a, R-E2a, R-E9, R-E10, R-E11.

Open:

- **SQ-22** The final edge-gate form (owner decision before any edge claim).
- **SQ-28** US30 data source (when US30 starts).

Questions for Yakitori (asked by the owner; defaults apply until answered):

- **YQ-1** Can the sweep candle itself also be the shift candle? Default: yes. Frequency in
  sample: 81 of 2,888 setups that reached a shift (2.8%).
- **YQ-2** A lower wick after the sweep but before the order (no close below the sweep low):
  stop under that lower low, or under the original sweep low? Default: under the lowest low
  (R-SM4). Frequency: 113 of 573 placed orders (19.7%); median extra risk 17%.
- **YQ-3** Which "new bearish CISD" cancels a pending buy limit? Any close below the open of the
  latest bullish run cancels most pullback entries (R-SM11). Default since 2026-10-20: rule c
  off; `any` runs as a comparison.
- **YQ-4** What kind of "Break" moves the stop to break-even? In the US30 example of
  2026-09-29 two "Break" levels came before "BE", at a level far above what the backtest uses
  (R-SM9: the first 5M close above the latest minor swing high confirmed after the fill).
  Default: R-SM9 (`breakeven = structure`). Frequency: 137 of the 360 trades of the main
  configuration (38%) leave at break-even (`reports/xauusd_in_sample_2026-10-20.md`).
- **YQ-5** Must the CISD be confirmed after the Shift, or may the close above the CISD line
  come before the Shift or on the Shift candle? The mentor's steps read Shift, then CISD;
  R-DT8 counts the confirmation from the sweep-low candle on, so the order is not required.
  Default: R-DT8 (order not required). Frequency in sample (current detectors on the data before
  the holdout, 2021-01-04 to 2025-02-11 without February–July 2023, sweeps that reached a shift
  and a confirmed CISD): CISD close before the Shift in 1,845 of 5,310 (34.7%), on the Shift
  candle in 2,210 (41.6%), after it in 1,255 (23.6%); TBS 1,327 / 1,596 / 842 of 3,765
  (35.2% / 42.4% / 22.4%), TS 518 / 614 / 413 of 1,545 (33.5% / 39.7% / 26.7%). Among the 573
  placed orders of the main configuration: 271 before, 259 on the same candle, 43 after.
  Only frequencies were counted; no result by this order was computed.

The YQ-1 and YQ-2 frequencies above were first written with spec v0.7, when the in-sample range
still included February–July 2023 (84 of 2,976 and 114 of 584, 19.5%); since v0.8 that range is
excluded, and the numbers are those of the default run `d6b2f7e9eb7f`, in sample only.

Recorded frequencies (in sample, default parameters, run of 2026-10-20): same-candle sweep and
shift in 81 of 2,888 setups that reached a shift (2.8%); the stop widened before the order in
113 of 573 placed orders (19.7%), with extra risk against the sweep-low risk of p10 2%, p25 6%,
median 17%, p75 32%, p90 47%, p95 76%, mean 27%, maximum 417% (23 orders up to 5%, 24 at
5–10%, 26 at 10–25%, 30 at 25–50%, 6 at 50–100%, 4 above 100%). The planned R:R after costs is
always computed with the widened stop (R-SM4, tested).

## 12. Decisions for review (PROVISIONAL)

Technical decisions taken by the implementing agent under the owner's working rule of
2026-10-19. Each has its reason at the referenced rule; the owner may overturn any of them.

| Ref | Decision | Why |
|---|---|---|
| R-D1b | HistData clock = London wall time − 5 h (not fixed UTC-5) | Daily break, Sunday open and payroll spikes all follow EU summer time; fixed UTC-5 puts 25,782 moving bars inside the daily break |
| R-D1c | M1→5M aggregation in a separate converter; partial 5M bars kept | One input format for the loader; minutes without quotes are not data loss |
| R-D1d | Conflicting re-sent minutes dropped with their whole 5M slot | Which copy is right cannot be known; no bar is built from doubtful data |
| R-D1e | EU summer-time Sunday: one-hour hole, week-opening candle incomplete | Keeps the 18:00 New York open consistent with every other Sunday |
| R-D1f | Price bounds of excluded slots used only for liquidity expiry | Recovers levels that certainly survived a hole without inventing bars |
| R-DT1 | Patterns never span an unexpected data hole | Candles across a hole are not consecutive |
| R-DT2 | Shorts = long logic on mirrored prices | One code path, symmetric by construction |
| R-DT3 | Level expiry at holes unless bounds prove it untouched | What happened in a hole is unknown |
| R-DT4 | Multi-level take refers to the highest level; undecided TS at data end | Nearest liquidity; causality |
| R-DT5 | Shift search from the close-back candle; invalidation first; fixed `sweep_low` | Literal reading of R-W3 and R-H2 |
| R-DT6 | Incomplete 4H candles cannot change bias; 4H hole resets to neutral | R-D8; unknown state after a hole |
| R-DT7 | ATR = Wilder RMA | Matches the charting platform the mentor uses |
| R-DT8 | CISD confirmation from the sweep-low candle; generic CISD once per run | Literal reading of R-I1/R-I2 |
| R-DT9 | 1H context needs two complete adjacent 1H candles | R-D8 |
| R-S4 | Intermediate swing confirmed with the next minor swing of the same kind | Earliest moment the comparison can be known |
| R-X2 | `context_valid_h` = 2 | Owner default, value provisional |
| R-H2 | `shift_timeout` = 36 | Owner default, value provisional |
| R-K3 | `timeout_n` = 48 | Owner default, value provisional |
| R-O4 | R:R after costs = `(TP − entry − cost) / (entry − SL + cost)` | Costs reduce the reward and enlarge the risk of a filled trade |
| R-O5 | Order placed at the close of the completing candle, active from the next | Closed-candle rule (R-E1) |
| R-C2 | `doji_rule = body_10pct` variant | Owner variant, threshold provisional |
| R-E11 | SL slippage measured in ticks | Instrument-independent count; can be changed |
| R-SM1–R-SM12 | State-machine conventions (bias checks, validity while waiting, placement time, 1H TP, rejections, order/position per candle, fill candle, break-even, holes, rule c variants, R definitions) | Literal readings of the owner's steps 1–9 with conservative choices where the order of events inside a candle is unknown |
| R-V6 | A setup belongs to the period of its order placement | The decision to trade is made then |
| R-V7 | Walk-forward details: per clean block, 2-month steps, complete windows only | Never joins data across the excluded range |
| R-EN1–R-EN5 | Placement order and busy rule, holdout approval text, run files and trial log, predeclared grids, chain through excluded/problem periods | Reproducible, countable runs without touching the holdout |
| R-P2, R-P4 | Trade-log fields and metric conventions (1R = initial risk, BE exits as own category) | Needed to make every number in the report reproducible |
| R-V3a | Frozen holdout boundary, flag-guarded holdout runs, predeclared grid and selection rule | Prevents tuning on the holdout |
| R-Q2 | Future-mutation and prefix-equivalence tests for every detector | Project rule for temporal code |
| R-Q4 | Recall match: same side, penetration candle within ±15 min of the mentor's sweep time; recall week = Sunday to Saturday 00:00 UTC with every open 5M slot present | Broker clocks and candle choice differ by a few candles; fixed before the mentor answers so the rule cannot be tuned to the answers |
| Data | Data quality June–October 2026: re-sent minutes split the 5M series into many segments (July 118, September 106, against 2–4 in other months), so bias-aligned sweeps per month fall (July 49, against about 90–260 in other months). These months are in the holdout; its sample is smaller and may be biased toward quieter days | Reported, not hidden; a cleaner source for this period or a later re-download would remove it |
| Data | US holiday early closes and Good Friday are not in the metals calendar | They appear as unexpected gaps; affected 1H/4H candles are incomplete and give no signal; the calendar is unchanged |

## Appendix A — Owner's original wording (Indonesian, verbatim)

> **Spesifikasi setup (long; short = cerminannya)**
>
> Kerangka: TTrades/ICT. Tiga timeframe: 4H (bias), 1H (konteks), 5M (eksekusi). Semua timeframe
> di-resample dari satu sumber data 5M supaya konsisten.
>
> Definisi dasar:
> - Swing minor (short-term): pola 3 candle, candle tengah punya high tertinggi (swing high) atau
>   low terendah (swing low). Hanya terkonfirmasi setelah candle kanan close (anti look-ahead).
> - Swing intermediate: swing minor yang lebih tinggi dari swing minor tepat sebelum dan
>   sesudahnya (cerminan untuk low). Dipakai untuk level likuiditas.
>
> Langkah:
> 1. BIAS (4H): bullish jika break struktur 4H terakhir ke atas (close di atas swing high 4H
>    terakhir). Hanya cari long saat bias bullish.
> 2. KONTEKS (1H, varian on/off): candle 1H menyapu low candle 1H sebelumnya lalu close kembali
>    di atasnya.
> 3. LIKUIDITAS: SSL = swing low intermediate di bawah harga; BSL = swing high intermediate /
>    external range high di atas harga (calon target).
> 4. SWEEP (5M), dua varian yang harus bisa dibandingkan:
>    - TS : wick menembus SSL, close kembali di atas SSL dalam <= k candle (default k=1).
>    - TBS: candle yang menembus SSL langsung close (body) kembali di atas SSL.
>    Simpan sweep_low = low terendah selama sweep.
> 5. SHIFT: close di atas swing high MINOR terakhir setelah sweep.
> 6. CISD: close di atas OPEN dari rangkaian candle bearish berturut-turut terakhir
>    (doji memutus rangkaian). Level = cisd_level. Wick saja tidak mengonfirmasi.
> 7. ORDER: buy limit di cisd_level.
>    SL = sweep_low - buffer (buffer: parameter, default 0; varian 0.1-0.25 x ATR).
>    TP = BSL terdekat di atas entry. Tolak setup jika R:R < min_rr (parameter).
> 8. BATAL (sebelum order terisi), urutan pengecekan per candle:
>    a. harga menyentuh TP sebelum order terisi;
>    b. candle close di bawah sweep_low;
>    c. muncul CISD bearish baru;
>    d. bias 4H berubah jadi bearish;
>    e. timeout: order menggantung > N candle (parameter).
> 9. MANAJEMEN: geser SL ke entry (BE) setelah break struktur pertama searah posisi
>    (varian: setelah +1R). Exit di TP atau SL.
> 10. SESI: semua sesi. Varian opsional nanti: filter rilis berita AS berdampak tinggi.
>
> **Asumsi eksekusi (wajib, konservatif)**
> - Sinyal hanya dari candle yang sudah close. Tidak boleh ada look-ahead bias.
> - Limit terisi jika low candle <= harga limit.
> - Jika SL dan TP tersentuh di candle yang sama: anggap SL dulu.
> - Biaya per trade: spread + komisi sebagai parameter per instrumen.
> - Satu posisi aktif per instrumen.
>
> **Data**
> - Instrumen awal: XAUUSD (lalu US30). Gunakan SATU sumber/broker secara konsisten, karena
>   harga CFD antar broker berbeda puluhan poin.
> - Input: CSV OHLCV 5M (timestamp, open, high, low, close, volume) di folder `data/`. Buat
>   loader yang memvalidasi kolom, timezone (simpan UTC, tampilkan WIB), gap, dan duplikat.
> - Volume di CFD/FX hanya tick volume: jangan jadikan fitur wajib.
>
> **Output dan evaluasi**
> - Log per trade: waktu setup, varian, entry, SL, TP, hasil (R), alasan batal jika batal.
> - Metrik: jumlah trade, win rate, rata-rata R, expectancy (R), profit factor, max drawdown (R),
>   win rate impas = 1/(1+R:R), semuanya SETELAH biaya.
> - Perbandingan wajib: TS vs TBS, konteks 1H on vs off, aturan batal (a) on vs off.
> - Validasi: pisahkan data in-sample dan holdout (holdout tidak disentuh saat tuning), lalu
>   walk-forward. Catat jumlah varian yang dicoba (risiko multiple testing).
> - Laporan ringkas dalam markdown di `reports/`.
>
> **Testing**
> - Unit test tiap detektor (swing, sweep TS/TBS, shift, CISD) dengan data candle sintetis kecil.
> - Regression test: buat fixture dari contoh nyata trade US30 mentor tanggal 29 Sep 2026
>   (sweep sekitar 15:00-15:30 WIB, entry di CISD, target tercapai sekitar 18:00 WIB) setelah
>   datanya tersedia.

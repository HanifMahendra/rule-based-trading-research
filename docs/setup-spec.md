# Mentor setup specification (rule-based backtester)

- Version: **spec v0.4 (draft)**, 2026-10-19. v0.4 confirms the 4H grid against TradingView
  (SQ-2) and records SQ-26 (TP fill rule, SL stop orders, SL slippage). Earlier: v0.2 recorded the owner's answers to SQ-1 to
  SQ-4 and SQ-22 and the float64/epsilon decision. v0.3 records SQ-24 and SQ-25, confirms R-D5
  and the time-based holdout, and adds `fill_through_ticks` and the per-instrument tick size.
- Decision record: `docs/decisions/001-pivot-to-rule-based-setup.md`
- This document is the **source of truth for the rule-based code**. Code that disagrees with it
  is a defect; a change of behavior starts with a change here, approved by the owner.
- Phase: rule-based backtester, **no ML**.
- The owner's original wording (Indonesian) is kept verbatim in Appendix A.

## 0. Conventions

Every rule has an identifier (`R-…`) that code, tests and trade logs refer to. Each rule has a
status:

- **OWNER** — stated by the owner. Implemented as written.
- **PROPOSED** — the implementing agent's reading or a gap filled by the agent. Not implemented
  until the owner confirms it; the linked open question (`SQ-n`, section 11) states the choice.
- **OPEN** — cannot be implemented until the owner answers the linked question.
- **PROVISIONAL** — an agent proposal implemented with the owner's go-ahead for that stage;
  the owner may still revise it, which then changes the code.

Long setups are specified below. **Short setups are the exact mirror** (high ↔ low, above ↔
below, bullish ↔ bearish, SSL ↔ BSL, buy ↔ sell). (OWNER)

Framework: TTrades/ICT. (OWNER)

## 1. Scope

| Item | Value | Status |
|---|---|---|
| Instruments | XAUUSD first, then US30 | OWNER |
| Timeframes | 4H bias, 1H context, 5M execution | OWNER |
| Source | One broker/source, used consistently for each instrument. XAUUSD: Dukascopy 5M bid | OWNER |
| Sessions | All sessions. Optional later variant: high-impact US news filter | OWNER |
| Direction | Long when 4H bias is bullish, short when bearish (mirror) | OWNER |
| Positions | At most one active position per instrument | OWNER |
| Orders | Simulation only. No order is ever sent to a broker or exchange (`RULES.md`) | OWNER |

## 2. Data and time

- **R-D1 (OWNER)** Input is a 5M OHLCV CSV with columns
  `timestamp, open, high, low, close, volume`, stored under the ignored root `data/` directory.
- **R-D1a (OWNER, SQ-1)** XAUUSD source: Dukascopy 5M, **bid** prices, timestamps in **UTC**.
  The owner supplies the CSV; no downloader is built.
- **R-D2 (OWNER)** The 1H and 4H series are resampled from the same 5M source; no other source
  is mixed in.
- **R-D3 (OWNER)** Timestamps are stored in UTC and displayed in WIB (Asia/Jakarta, UTC+7).
- **R-D4 (OWNER)** The loader validates columns, timezone, gaps and duplicates.
- **R-D5 (OWNER, confirmed 2026-10-19)** Validation details:
  - the CSV's source timezone is a required, explicit parameter (`UTC` for Dukascopy).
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
  candle and the OHLC differences. TradingView's XAUUSD feed is not Dukascopy, so prices may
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
- **R-T2 (PROPOSED)** Every detected object carries two times: `anchor_time` (the candle the
  pattern refers to, as drawn on a chart) and `confirmed_at` (the close time at which it became
  knowable). Logic at 5M candle `t` may use an object only if `confirmed_at ≤ close(t)`.
- **R-T3 (PROPOSED)** A 1H or 4H candle is visible to 5M logic only after it has closed, that
  is at the close of the last 5M candle inside it.

## 4. Definitions

- **R-C1 (PROPOSED)** Bullish candle: `close > open`. Bearish candle: `close < open`.
- **R-C2 (OPEN, SQ-12)** Doji: a candle that breaks a bearish/bullish run. Needs a definition
  (exactly `close == open`, or body at most a fraction of the range).
- **R-S1 (OWNER) Minor swing** (short-term): a 3-candle pattern in which the middle candle has
  the highest high (swing high) or the lowest low (swing low). It is confirmed only after the
  right-hand candle has closed: `confirmed_at = close(right candle)`.
- **R-S2 (OPEN, SQ-5)** Ties (an equal high or low on the left or right) need a rule. Proposal:
  strict inequality on both sides, so equal highs are not a swing.
- **R-S3 (OWNER) Intermediate swing**: a minor swing high that is higher than the minor swing
  high immediately before it and the one immediately after it (mirror for lows). Used for
  liquidity levels.
- **R-S4 (PROPOSED)** An intermediate swing is confirmed only when the next minor swing of the
  same kind is confirmed: `confirmed_at = confirmed_at(next minor swing)`.

## 5. Setup steps (long)

### Step 1 — Bias (4H)

- **R-B1 (OWNER)** Bias is bullish if the last 4H structure break was upward: a 4H candle
  **closed** above the last 4H swing high. Long setups are searched only while bias is bullish.
- **R-B2 (OPEN, SQ-6)** Open details: minor or intermediate 4H swing; the initial state before
  the first break (proposal: neutral, no setups); whether the bias stays bullish until a 4H
  close below the last 4H swing low (proposal: yes).

### Step 2 — Context (1H), variant on/off

- **R-X1 (OWNER)** A 1H candle sweeps the previous 1H candle's low and then closes back above
  it. Variant switch `context_1h ∈ {on, off}`.
- **R-X2 (OPEN, SQ-7)** Which 1H candle must satisfy R-X1 relative to the 5M sweep, and for how
  long a context stays valid.

### Step 3 — Liquidity

- **R-L1 (OWNER)** SSL = an intermediate swing low below price. BSL = an intermediate swing high
  or the external range high above price (target candidates).
- **R-L2 (OPEN, SQ-8)** Timeframe of the swings, nearest versus most recent, unswept only, and
  the definition of "external range high".

### Step 4 — Sweep (5M), two variants compared

- **R-W1 (OWNER) TS**: a wick trades below SSL and a candle closes back above SSL within at most
  `k` candles (default `k = 1`).
- **R-W2 (OWNER) TBS**: the candle that trades below SSL itself closes (body) back above SSL.
- **R-W3 (OWNER)** Store `sweep_low` = the lowest low during the sweep.
- **R-W4 (OPEN, SQ-9, SQ-10)** Whether `k` counts the penetrating candle, whether TS includes
  TBS cases, and whether "below/above" is strict. Proposal: penetration means `low < SSL`,
  close back means `close > SSL`; TBS = the penetrating candle closes above SSL; TS = the
  penetrating candle closes at or below SSL and one of the next `k` candles closes above SSL.
  The variants are then disjoint. `sweep_low` covers the penetrating candle through the
  close-back candle.

### Step 5 — Shift

- **R-H1 (OWNER)** After the sweep, a candle closes above the last **minor** swing high.
- **R-H2 (OPEN, SQ-11)** Which swing high is "last" (proposal: the last confirmed 5M minor swing
  high before the sweep began), any time limit, and what happens if price closes below
  `sweep_low` before the shift (proposal: the setup ends).

### Step 6 — CISD

- **R-I1 (OWNER)** A candle closes above the **open** of the last run of consecutive bearish
  candles. A doji breaks the run. That open is `cisd_level`. A wick alone never confirms.
- **R-I2 (OPEN, SQ-12)** Which candle's open (proposal: the first candle of the run), which run
  (proposal: the last bearish run ending at or before the candle that set `sweep_low`), the doji
  definition, and the required order of shift and CISD (before, after or the same candle).

### Step 7 — Order

- **R-O1 (OWNER)** Buy limit at `cisd_level`.
- **R-O2 (OWNER)** `SL = sweep_low − buffer`. `buffer` is a parameter, default 0; variants
  `0.1–0.25 × ATR`.
- **R-O3 (OWNER)** `TP` = the nearest BSL above entry.
- **R-O4 (OWNER)** Reject the setup if `R:R < min_rr` (parameter), with
  `R:R = (TP − entry) / (entry − SL)`.
- **R-O5 (PROPOSED)** The order is placed at the close of the candle that completes all steps
  and can fill from the next candle on.
- **R-O6 (OPEN, SQ-14)** BSL timeframe and state, R:R before or after costs, ATR timeframe and
  period, default `min_rr`.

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
- **R-K2 (OPEN, SQ-15, SQ-16, SQ-17)** Interaction of intrabar events with close-based
  conditions. Conditions a and e can act within a candle; b, c and d are known only at the
  candle's close. Proposal: within a candle, a fill (`low ≤ limit`) takes effect before b/c/d of
  that same candle; if the same candle touches both the limit and TP, assume TP came first (with
  `cancel_a = on` the order is cancelled; with `off` it fills, and TP cannot be taken in that
  candle). A bearish CISD is the mirror of R-I1 and counts only if confirmed after the order was
  placed. `N` counts 5M candles; default to be set by the owner.

### Step 9 — Management

- **R-M1 (OWNER)** Move SL to entry (break-even) after the first structure break in the
  direction of the position. Variant: after +1R.
- **R-M2 (OWNER)** Exit at TP or SL.
- **R-M3 (OPEN, SQ-18)** Which structure break counts (proposal: a 5M close above the last
  confirmed minor swing high, confirmed after the fill); the moved SL is effective from the next
  candle.

### Step 10 — Sessions

- **R-N1 (OWNER)** All sessions. A high-impact US news filter is a later optional variant.

## 6. Execution assumptions (conservative)

- **R-E1 (OWNER)** Signals come only from closed candles.
- **R-E2 (OWNER)** A buy limit fills if the candle's `low ≤ limit price`.
- **R-E2a (OWNER, SQ-25)** Fill strictness is a parameter separate from the epsilon:
  `fill_through_ticks` (default 0 = touch fills; variant 1 tick). A buy limit fills when
  `low ≤ limit − fill_through_ticks × tick_size` (within epsilon); a sell limit when
  `high ≥ limit + fill_through_ticks × tick_size`. It applies to entry limits and, per SQ-26,
  to take-profit exits (a long position's TP is a sell limit).
- **R-E3 (OWNER)** If SL and TP are both touched in the same candle, SL is assumed first.
- **R-E11 (OWNER, SQ-26)** The SL is a stop order: it triggers as soon as price touches it
  (within epsilon), with no trade-through requirement (conservative). Its fill price includes
  `sl_slippage_ticks` of adverse slippage, default 0, reserved for later variants. Measuring
  slippage in ticks (like `fill_through_ticks`) is an agent choice the owner may change.
- **R-E4 (OWNER)** Cost per trade = spread + commission, parameters per instrument.
- **R-E5 (OWNER)** One active position per instrument.
- **R-E6 (PROPOSED, SQ-13)** The fill price is the limit price, even if the candle opens below it
  (no price improvement). Costs are deducted from the result; they do not move the fill trigger.
- **R-E7 (PROPOSED, SQ-20)** If a candle opens beyond SL (gap, for example after a weekend), the
  exit is at that open (worse than SL). If it opens beyond TP, the exit is at TP (no
  improvement). Swap/financing is not modeled in this phase and is reported as a limitation.
- **R-E9 (OWNER)** Prices are float64. Every price comparison in trading logic (fill, SL, TP,
  sweep, close-back, structure breaks) uses an epsilon tolerance, never exact equality.
  Epsilon = `1e-6` in price units (SQ-25); it only absorbs float noise and must stay below half
  a tick.
- **R-E10 (OWNER, SQ-25)** `tick_size` is a parameter per instrument. Its XAUUSD value for the
  Dukascopy source is SQ-27.
- **R-E8 (PROPOSED, SQ-19)** While a setup has a pending order or an open position, new setups
  on the same instrument are not taken; they are logged as `skipped_busy`.

## 7. Parameters and variants

| Parameter | Meaning | Default | Variants | Status |
|---|---|---|---|---|
| `sweep_variant` | Sweep rule | — | `TS`, `TBS` | OWNER |
| `k` | TS close-back window (candles) | 1 | — | OWNER |
| `context_1h` | 1H context filter | — | on, off | OWNER |
| `cancel_a` | Cancel on TP touch before fill | — | on, off | OWNER |
| `buffer` | SL buffer below `sweep_low` | 0 | 0.1–0.25 × ATR | OWNER |
| `atr_period`, ATR timeframe | For the buffer | unknown | — | OPEN (SQ-14) |
| `min_rr` | Minimum R:R | unknown | — | OPEN (SQ-21) |
| `timeout_n` | Pending-order timeout (5M candles) | unknown | — | OPEN (SQ-17) |
| `breakeven` | BE trigger | structure | +1R | OWNER |
| `spread`, `commission` | Cost per trade, per instrument | unknown | — | OPEN (SQ-21) |
| `fill_through_ticks` | Ticks price must trade beyond an entry or TP limit | 0 (touch) | 1 | OWNER |
| `sl_slippage_ticks` | Adverse slippage on SL stop fills | 0 | later | OWNER (unit: agent) |
| `tick_size` | Price increment, per instrument | unknown for XAUUSD | — | OPEN (SQ-27) |
| `price_epsilon` | Float comparison tolerance (price units) | 1e-6 | — | OWNER |

The mandatory comparisons (section 8) span `sweep_variant × context_1h × cancel_a` = 8
configurations. Every configuration that is run counts as a trial (section 9).

## 8. Output

- **R-P1 (OWNER) Trade log** per setup: setup time, variant, entry, SL, TP, result in R, and the
  cancellation reason if cancelled.
- **R-P2 (PROPOSED)** Additional log fields: setup id, direction, SSL/BSL levels, `sweep_low`,
  `cisd_level`, the times of sweep, shift, CISD, order, fill, BE move and exit (UTC and WIB),
  planned R:R, gross R, cost in R, net R, exit type (`TP`, `SL`, `BE`). Trade logs are written
  under the ignored `artifacts/` directory and never overwrite an existing file.
- **R-P3 (OWNER) Metrics, all after costs:** number of trades, win rate, average R, expectancy
  (R), profit factor, maximum drawdown (R), break-even win rate `= 1 / (1 + R:R)`.
- **R-P4 (PROPOSED) Metric conventions:**
  - 1R = the initial risk `entry − SL` at placement (unchanged by a BE move);
  - `cost_R = (spread + commission) / (entry − SL)`, both in price units;
    `net_R = gross_R − cost_R`;
  - a win is `net_R > 0`; a BE exit (net slightly negative) is reported as its own category;
  - expectancy = mean `net_R` (this equals "average R"; both are reported, with average win R
    and average loss R as well);
  - profit factor = sum of positive `net_R` / |sum of negative `net_R`|;
  - maximum drawdown = the largest peak-to-trough fall of cumulative `net_R` in exit order;
  - break-even win rate uses the realized payoff `R:R = avg win R / |avg loss R|`.
- **R-P5 (OWNER) Mandatory comparisons:** TS vs TBS; 1H context on vs off; cancel rule (a) on
  vs off.
- **R-P6 (OWNER)** A short Markdown report under `reports/`.

## 9. Validation

- **R-V1 (OWNER)** Split the data into in-sample and holdout. The holdout is not touched during
  tuning. Then walk-forward.
- **R-V2 (OWNER)** Record the number of variants tried (multiple-testing risk).
- **R-V3 (OWNER, SQ-4)** Holdout = the **last 25%** of the data, untouched during development
  and tuning. Walk-forward on the remaining data: **6-month train, 2-month test, rolling**.
- **R-V3a (PROPOSED)** The holdout boundary is computed once from the full dataset and frozen
  in configuration before the first run. The code refuses to evaluate the holdout without an
  explicit flag, and each holdout evaluation is recorded in the experiment log
  (`artifacts/experiments/log.jsonl`). The walk-forward parameter grid and the selection
  criterion on each training window are predeclared (proposal: expectancy in R with a minimum
  trade count).
- **R-V3b (OWNER, confirmed 2026-10-19)** "25%" is measured in time, not in bars.
- **R-V4 (OWNER, `RULES.md` rule 17)** No result is called edge unless it passes the edge gate.
- **R-V5 (OWNER, SQ-22)** Reports are in R. The edge comparison is a **random-entry baseline
  with identical exit rules** (same SL, TP, BE and cancellation logic). Until the owner makes a
  final decision on how rule 17 applies, every report states that it is **not an edge-gate
  evaluation**.

## 10. Testing

- **R-Q1 (OWNER)** Unit tests for every detector (swing, sweep TS/TBS, shift, CISD) on small
  synthetic candle data.
- **R-Q2 (PROPOSED)** Future-mutation tests (changing candles after `confirmed_at` never changes
  an earlier event) and prefix-equivalence tests for every detector, as the project requires
  for temporal code.
- **R-Q3 (OWNER)** Regression fixture from a real US30 trade by the mentor on 2026-09-29: sweep
  around 15:00–15:30 WIB (08:00–08:30 UTC), entry at the CISD, target reached around 18:00 WIB
  (11:00 UTC). Built once the data from the chosen source is available (SQ-23).

## 11. Open questions for the owner

Answered for the **loader** (2026-10-19):

- **SQ-1** Answered: Dukascopy XAUUSD 5M, bid, UTC (R-D1a). The US30 source is still open.
- **SQ-2** Answered and **confirmed**: TradingView forex/metals grid, anchor 17:00
  America/New_York, as a parameter. Verified manually by the owner on three candle open times
  across both DST regimes; those observations are automated tests (R-D7, R-D7b, R-D7c).
- **SQ-3** Answered: incomplete candles are flagged and never produce signals (R-D8).
- **SQ-4** Answered: holdout = last 25%; walk-forward 6-month train, 2-month test, rolling (R-V3).

Raised while building the loader:

- **SQ-24** Answered: flat zero-volume bars in closed windows are dropped and counted; moving
  bars there fail the load (R-D5a).
- **SQ-25** Answered: epsilon `1e-6`; `fill_through_ticks` (default 0, variant 1) separate from
  it; tick size per instrument (R-E2a, R-E9, R-E10). Correction: v0.2 called 0.001 the XAUUSD
  price step; that was not verified.
- **SQ-26** Answered: `fill_through_ticks` also applies to the TP exit; the SL is a stop order
  that fills on touch, with `sl_slippage_ticks` (default 0) for later (R-E2a, R-E11).
- **SQ-27** XAUUSD `tick_size`: to be derived from the Dukascopy CSV (decimal places and the
  smallest price increment that occurs). Blocked: the download failed because the internet
  provider's DNS blocks `datafeed.dukascopy.com` (2026-10-19).

Needed before the **detectors**:

- **SQ-5** Swing ties (equal highs/lows): proposal strict inequality.
- **SQ-6** 4H bias: minor or intermediate swing; initial state; bearish flip rule.
- **SQ-7** 1H context: which 1H candle relative to the 5M sweep, and how long it stays valid.
- **SQ-8** Liquidity: swing timeframe (5M, 1H, 4H), nearest or most recent, unswept only, and the
  definition of "external range high".
- **SQ-9** TS/TBS: does `k` include the penetrating candle; are the variants disjoint?
- **SQ-10** Strict or non-strict comparisons for penetration and close-back.
- **SQ-11** Shift: which minor swing high; time limit; behavior after a close below `sweep_low`.
- **SQ-12** CISD: which candle's open, which bearish run, doji definition, order of shift and
  CISD.

Needed before the **state machine and engine**:

- **SQ-13** Fill price at the limit (no improvement) and costs as a deduction only: confirm.
- **SQ-14** BSL timeframe/state, R:R before or after costs, ATR timeframe and period.
- **SQ-15** Same-candle ordering of fill, TP touch and close-based cancellations (proposal in
  R-K2).
- **SQ-16** Bearish CISD for cancellation (c): mirror of R-I1, confirmed after placement?
- **SQ-17** Default timeout `N`.
- **SQ-18** Which structure break moves SL to break-even.
- **SQ-19** New setups while busy: ignore and log (proposal), or replace a pending order?
- **SQ-20** Gap exits beyond SL at the open (proposal); swap ignored in this phase?
- **SQ-21** Defaults for `min_rr`, `spread` and `commission` for XAUUSD (in price units).

Needed before the **report** and any edge claim:

- **SQ-22** Partly answered: reports in R plus a random-entry baseline with identical exit
  rules (R-V5). Still open: the final form of the rule 17 gate for this setup (for example the
  percentile against that baseline plus the Deflated Sharpe Ratio on per-trade net R).
- **SQ-23** For the US30 fixture: the mentor's exact sweep, entry, SL and TP levels, and data from
  the same source.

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

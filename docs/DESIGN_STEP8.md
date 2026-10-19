# Step 8 design: multi-asset foundation, ledger v2 and model plan

Status: **design only, nothing here is implemented** (2026-10-18). This replaces the cancelled
equity PIT-1 milestone and the old Phase 6 plan. It follows `VISION.md` and `RULES.md`. Every
implementation step below needs owner approval, tests first, and its own decision record.

> **Superseded by docs/decisions/001** (2026-10-19), in part: sections 1.2, 3, 6.2, 7, 8 and 9
> no longer apply. Sections 1.4 (cost concepts), 2.5 (worst-case intrabar ordering) and 6.1
> (detector contract) remain useful references. Kept unchanged below as the historical record.

Labels used throughout:
- **ASSUMPTION**: a convention chosen here, to be confirmed by the owner or by data.
- **TO VERIFY**: an external fact (file layout, license, rate) not verified in this session.

## 0. Principles

1. Asset-agnostic core with per-instrument specifications. No instrument-specific branching in
   strategies, detectors or the ledger.
2. Only closed candles enter features (rule 18). Every derived object carries the time at which
   it became knowable, not only the bar it refers to.
3. Raw data is immutable, content-addressed, cached locally and never committed (`data/` is
   ignored). Normalized datasets are v2+ snapshots that name their raw parents.
4. Everything stays `RESEARCH_ONLY` until a trusted verifier exists (rules 13–14). New sources do
   not change that.
5. Fail closed: unknown units, mixed timestamp formats, missing ticks, or ambiguous fills raise
   errors instead of being guessed.
6. v1 code and results stay untouched. Every new behavior gets a new version.

## 1. Asset-class abstraction

### 1.1 Instrument specification

A frozen `InstrumentSpec` (new module, for example `instruments.py`) describes everything that
differs between instruments:

| Field | Meaning |
|---|---|
| `symbol`, `asset_class` | `CRYPTO_SPOT`, `CRYPTO_PERP`, `FX_SPOT`, `METAL_SPOT` (`EQUITY` testbed) |
| `base`, `quote`, `account_currency` | For example EUR/USD; the account currency is USD |
| `price_increment`, `quantity_step`, `min_notional`, `contract_size` | Rounding and order validity |
| `calendar`, `day_boundary`, `week_boundary` | From `market_data/calendars.py`, configurable |
| `price_basis` | `TRADE` (crypto), or `BID`/`ASK`/`MID` (OTC), see 1.3 |
| `volume_kind` | `TRADED_BASE` (Binance), `TICK_COUNT` (FX/gold; tick volume, not traded size) |
| `historical_source`, `live_source` | Adapter identifiers |
| `cost_model`, `carry_model`, `margin_model` | See 1.4 and 2 |
| `usd_legs` | How a position maps to currency exposures for rule 19 |

### 1.2 Proposed defaults for the five instruments

> **Superseded by docs/decisions/001**: only XAUUSD (then US30) is in scope, from one
> broker 5M CSV source.

| Instrument | Class | Calendar / day boundary | Historical | Live | Volume | ASSUMPTIONS |
|---|---|---|---|---|---|---|
| BTCUSDT | crypto, spot or USDⓈ-M perp (open question Q1) | 24/7, 00:00 UTC; week Monday 00:00 UTC | Binance public data | Binance WS + REST | traded base | USDT ≈ USD (1:1, flagged) |
| ETHUSDT | as BTCUSDT | as BTCUSDT | Binance public data | Binance WS + REST | traded base | as BTCUSDT |
| EURUSD | FX spot | FX 24/5, 17:00 New York; week Sunday 17:00 NY | Dukascopy bid/ask ticks | broker API (for example MT5) | tick count | holidays closed |
| USDJPY | FX spot | as EURUSD | Dukascopy | broker API | tick count | P&L in JPY, converted |
| XAUUSD | metal spot | metals: Sunday 18:00 open, 1h break after 17:00 NY | Dukascopy | broker API | tick count | contract size from the broker |

Day and week boundaries are configurable per asset class because they change PDH/PDL/PWH/PWL.
The defaults above are ASSUMPTIONS until the owner confirms that they match the TradingView
settings used for visual validation.

### 1.3 OTC price basis

- Store both bid and ask, at tick level for the raw data and as bars after normalization.
- Features and signals use **mid** bars ((bid + ask) / 2). Mid is stable across brokers and does
  not mix spread widening into price structure.
- Fills use the side-correct quote: buy at ask, sell at bid, taken from the fill-time bar or tick.
  The spread is therefore an explicit cost and is never hidden in the signal price.
- TradingView FX charts are usually bid-based (TO VERIFY for the owner's feed). Detector exports
  for visual comparison can be generated on bid as well as on mid (see 6.4).

### 1.4 Cost and carry models

A `CostModel` returns fill price and fees; a `CarryModel` returns cash flows for holding periods.

| Component | Crypto | FX / gold |
|---|---|---|
| Spread | Implicit in trade prices; slippage in bps | Observed bid/ask at the fill time; plus a per-session spread schedule (Asia, London, New York, rollover, holiday thin) used as a floor and for stress tests |
| Commission | Maker/taker rate (market orders are taker); tier and fee-token discounts are configurable, VIP0 default (TO VERIFY) | Per-lot commission or spread-only account (broker-specific, open question Q3) |
| Slippage | bps on top of the reference price, configurable | Extra pips on top of the quote, configurable |
| Carry | Perp funding at funding timestamps on notional (TO VERIFY interval per symbol; historical funding rates from Binance public data, TO VERIFY) | Swap/rollover at 17:00 NY for positions held across it; triple charge on the configured weekday (commonly Wednesday, ASSUMPTION); rates are broker-specific, so they are a configurable annualized long/short rate per instrument, with scenario bands until broker data exists |

The costs of every simulation go into its report, so each strategy also gets a sensitivity run with
doubled spread and swap.

## 2. Ledger v2: shorts, margin, leverage, multi-currency carry

FX cannot be tested properly without short positions, so this ledger is the prerequisite for any
FX/gold strategy evaluation. The v1 long-only `Ledger` stays unchanged for the testbed.

### 2.1 State

- Account currency USD. Cash balances per currency (USD, USDT, JPY, …) instead of a single cash
  value. Conversion to USD uses the instrument's own quote, or a configured conversion pair,
  at each mark (for example JPY via USDJPY).
- Signed positions per instrument: quantity, average entry price, remaining basis, accrued carry.
- Decimal arithmetic, immutable states, replayable fills, and the cached fill index (as in v1).

### 2.2 Trades

- Increasing a position adds to the basis. Reducing a position realizes P&L against the average
  entry price. A fill that crosses zero is split into two explicit legs, close then open, both
  recorded. Round trips (`backtest/roundtrips.py`) already use signed quantities.
- Shorts pay carry where applicable. Crypto spot shorts need borrowing; if the owner chooses
  perps (Q1), shorts use the same margin model.

### 2.3 Margin and leverage

- Initial margin = notional / leverage, converted to USD. Leverage caps come from the risk
  configuration and are never set by models.
- An order that would exceed initial margin is rejected without side effects, like the v1
  overdraft rule.
- If equity falls below maintenance margin at a mark, a forced-liquidation event is generated
  and recorded explicitly. Stop-out level and order are configurable (broker-specific,
  ASSUMPTION), and liquidation is never silent.
- Free margin, margin level and per-currency exposure are part of every snapshot.

### 2.4 Identities and tests

At every mark: `equity_usd - initial_usd = realized + unrealized + carry - fees`, with every term
in USD at the documented conversion. Tests include hand-computed long/short/flip examples,
carry over rollover and funding timestamps, the triple-swap day, JPY conversion, margin
rejection, forced liquidation, seeded random conservation, replay and branching. Future-mutation
invariance is tested as in Phase 3.

### 2.5 Execution model

- Default: market orders decided at bar close t and filled at bar t+1 open, using the
  side-correct quote (as in v1, now per instrument).
- SMC strategies need limit entries (for example at an FVG) and stops. These are evaluated
  intrabar on a lower resolution (Dukascopy ticks; Binance 1m klines). When the bar data
  cannot show whether the stop or the target was hit first, the worst case is assumed.
- Rule 19: each position maps to currency legs (EURUSD long: +EUR, −USD; USDJPY long: +USD,
  −JPY; XAUUSD long: +XAU, −USD; BTCUSDT long: +BTC, −USDT counted as USD). Snapshots report the
  net USD exposure for the future risk engine.

## 3. Historical data pipelines

> **Superseded by docs/decisions/001** for now: the Binance and Dukascopy pipelines are
> not built. Input is a single-broker 5M CSV (`docs/setup-spec.md` section 2).

### 3.1 Binance public data (crypto)

- Source: `data.binance.vision` monthly and daily kline archives (zip of CSV) with published
  checksum files. Exact path layout and checksum format are TO VERIFY on the first download.
  License and terms of use are TO VERIFY before use (owner requirement).
- Download politely: static files, one request at a time, a fixed delay, retry with backoff.
  Raw zips are stored immutably at `data/raw/binance/...` under their SHA256 and are never
  committed.
- Parser: 12 columns (open time, OHLC, volume, close time, quote volume, trade count, taker
  buy base/quote volume, ignore), column order TO VERIFY.
- **Timestamp units**: milliseconds before 2025-01-01 and **microseconds since 2025-01-01 (spot)**.
  The parser detects the unit per file from magnitude: milliseconds are about 1.7e12 for current
  dates, microseconds about 1.7e15. It then requires (1) one unit within a file, (2) every open
  time inside the file's month or day, (3) `close_time = open_time + interval - 1 unit` (the exact
  offset in the microsecond era is TO VERIFY), and (4)
  the unit consistent with the file's date relative to 2025-01-01. Any violation fails closed.
  Whether futures archives switched too is TO VERIFY. Tests cover December 2024 / January 2025
  fixtures, mixed-unit files, out-of-range times and truncated rows.
- Normalization: UTC open-time labels, closed-candle guard (24/7 calendar), duplicate and gap
  reports (exchange outages are reported, never filled), 1h as the base resolution, 4h and daily
  resampled at the configured boundary, plus 1m for intrabar fills (2.5).

### 3.2 Dukascopy (FX and gold)

- There is **no official public API**. Historical tick files are available per instrument-hour
  (`.bi5`, LZMA-compressed fixed-size records of time offset, ask, bid and volumes, with an
  instrument-specific price scale). URL pattern, record layout, month indexing and price scale are
  community-documented, so all are TO VERIFY empirically against known quotes before any use.
  Terms of use are TO VERIFY.
- **Conservative rate limit**: one request at a time, at least one second between requests
  (configurable), exponential backoff on errors and throttling, a daily request cap, resumable
  progress. A descriptive User-Agent; no parallel crawling.
- **Local cache**: each raw hour is stored immutably at
  `data/raw/dukascopy/<symbol>/<yyyy>/<mm>/<dd>/<hh>.bi5` with a SHA256 manifest. Empty hours
  (weekends, closures) are recorded as "no ticks", not as errors. **Raw data is never committed.**
- Bars: 1h bid, ask and mid OHLC; tick count as tick volume; spread statistics (open, mean,
  median, max); tick coverage. Bars without ticks are absent, never fabricated.
- Calendar validation: hourly tick counts are compared with the calendar's open/closed windows,
  including Sunday opens, the gold daily break and Christmas/New Year. Mismatches are reported per
  year, and the defaults are adjusted only by an owner decision.

### 3.3 Snapshots and governance

Normalized intraday data uses a manifest v3 (an extension of v2) that adds timeframe, price basis,
volume kind, instrument spec hash, raw parent hashes and parser version. Datasets remain
`RESEARCH_ONLY`. Archives that are immutable once published could later support certification.
Whether Binance or Dukascopy revise published history is TO VERIFY by re-downloading samples and
comparing hashes.

## 4. Live pipelines (later phases, paper only)

- **Binance**: WebSocket kline streams (`<symbol>@kline_1h`, `_4h`). Only messages whose kline is
  flagged closed (`k.x == true`) are processed. Reconnect gaps are backfilled through the REST
  klines endpoint, accepting only bars whose close time is in the past by exchange server time.
  Messages are deduplicated by open time, WS and REST bars are cross-checked, and every
  correction is logged.
- **FX/gold**: the execution broker's API, for example MetaTrader 5. The MT5 Python package is
  Windows-only and needs a running terminal (TO VERIFY). Credentials only come from the
  environment (never committed, never printed). Broker server time zones (often UTC+2/+3) are
  mapped to UTC explicitly, and only bars whose close has passed are accepted. Whether MT5 bars
  are bid-based and how spread is reported are TO VERIFY.
- No order path exists until the risk engine, paper broker and owner approvals do (rules 1–5,
  15–17). Testnet orders also need explicit owner permission.

## 5. Train–serve skew validation

For each instrument, collect the live source in parallel with the historical source for an
agreed period (proposal: at least four weeks, Q6) and compare:

1. Bars: timestamp alignment, missing or extra bars, OHLC differences (pips or bps), daily and
   weekly boundary alignment.
2. Spreads: distribution by session, and rollover/holiday widening.
3. Detector events (FVG, MSS, …): precision/recall of the same events on both sources.
4. Features and model outputs: distribution shift and prediction disagreement.
5. Costs: modeled versus broker-reported spread, commission and swap.

The owner sets acceptance thresholds before the data is seen (Q6). If a source fails, the model
is retrained on broker-like data, or the instrument is excluded.

## 6. Concept detectors (model a)

### 6.1 Contract

Each detector is a pure function of the closed-bar prefix of one instrument and timeframe (SMT
uses two instruments). It emits events with:

| Field | Meaning |
|---|---|
| `instrument`, `timeframe`, `concept`, `direction` | For example `EURUSD`, `1h`, `FVG`, `BULLISH` |
| `anchor_time` | The bar the pattern refers to (what TradingView draws) |
| `confirmed_at` | The close time at which the event became knowable; features may use it only from then |
| `levels` | Price levels (gap top/bottom, broken swing, …) |
| `definition_version`, `definition_status` | `CONFIRMED` (matches the owner's Pine Script) or `ASSUMPTION` |
| `parameters` | Every tunable value, predeclared per experiment |

The difference between `anchor_time` and `confirmed_at` is essential. A swing high at bar t with
k confirming bars is only knowable at t+k; using it at t would be look-ahead.

### 6.2 Implementation order

> **Superseded by docs/decisions/001**: detectors follow `docs/setup-spec.md` (swing, sweep
> TS/TBS, shift, CISD, liquidity, 4H bias, 1H context). The contract in 6.1
> (`anchor_time` versus `confirmed_at`) is still the intended convention.

1. Swing points HH/HL/LH/LL (pivot with left/right confirmation); every structure concept depends on them.
2. PDH/PDL/PWH/PWL (depend on the configured day/week boundary).
3. FVG (three-candle imbalance, known at the third candle's close), including mitigation/fill state.
4. MSS/BMS (break of a confirmed swing; body close versus wick per TTrades definition).
5. CISD (change in state of delivery; definitions vary, so it waits for the owner's script).
6. SMT divergence (needs aligned bars of a correlated pair; pairs are an owner decision, Q8).

Each detector starts as `ASSUMPTION` and becomes `CONFIRMED` only after the owner supplies or
approves the Pine Script definition and the export matches the TradingView indicator on agreed
sample periods.

### 6.3 Tests

Hand-built fixtures for every rule; future-mutation tests (changing bars after `confirmed_at`
never changes the event); prefix equivalence (running on a prefix gives the same events up to
that time); calendar edges (weekend, rollover, holiday); golden cases from the owner's TradingView
comparisons.

### 6.4 Export for visual validation

CSV and JSON with `anchor_time` (UTC and New York), `confirmed_at`, concept, direction, levels,
timeframe, price basis and definition status. The owner overlays them in TradingView. A
generated Pine Script that draws the exported events could help (optional, Q9). TradingView is
never a data source.

### 6.5 Features and labels

Numeric features derived from events, for example ATR-normalized distance to the nearest open FVG,
bars since the last MSS, position relative to PDH/PDL, and swing structure state, plus the existing
dimensionless technical features. The label definition (for example a direction over N bars, or
the outcome of a rule-based trade with stop and target) must be predeclared by the owner (Q7)
before any fit.

## 7. Model plan (a) → (b) → (c)

> **Superseded by docs/decisions/001**: no ML in the current phase; ML later only as a
> filter (meta-labeling) and concept detector; CNN deferred.

- **(a)**: logistic regression and gradient boosting on detector and technical features. Each
  instrument and timeframe is evaluated walk-forward with purged, embargoed folds. Every attempt
  goes to the experiment log, and DSR counts all logged trials. Baselines are buy-and-hold of the
  same asset and the matched random-entry distribution, long and short (ledger v2). Edge gate:
  random-entry Sharpe percentile > 95 AND DSR ≥ 0.95, out of sample.
- **(b)**: CNN on charts rendered by this project. Each image is a window of W closed bars ending
  at t, with deterministic styling and price scaling normalized by ATR, and no future or
  annotation leakage. It uses the same folds, labels and costs as (a). It is kept only if it beats
  (a) out of sample on the same periods. Compute (CPU only or a local GPU) and any new
  dependencies need owner approval (Q10).
- **(c)**: fusion of (a) and (b), only if (b) adds out-of-sample value beyond (a) by a predeclared
  margin, and it must pass the edge gate itself.
- Explanations: (a) reports the detector events behind each signal. SHAP-type attributions would
  add a dependency (owner approval).

## 8. Revised roadmap for phases 6–17 (proposal)

> **Superseded by docs/decisions/001**: this proposal was never approved and is replaced by
> the work order spec → loader → detectors → state machine → backtest engine → report.

| Phase | Deliverable | Gate |
|---|---|---|
| 6 | Instrument specs, Binance and Dukascopy historical pipelines, calendar validation against tick gaps | Parser tests incl. ms/µs; license check; owner calendar decision |
| 7 | Ledger v2 (shorts, margin/leverage, multi-currency, swap/funding, intrabar stops/limits) and cost models | Accounting review by the reviewer role |
| 8 | Concept detectors and export; owner visual validation | Each detector CONFIRMED or explicitly ASSUMPTION |
| 9 | Model (a) research, walk-forward, random-entry and DSR | **Edge gate**; if no strategy passes, loop back to signal research |
| 10 | Model (b) CNN ablation; (c) fusion only if justified | Beats (a) out of sample |
| 11 | Independent deterministic risk engine (USD aggregation, limits) and supervision gateway | Risk review |
| 12 | Live data feeds and paper broker simulator; train–serve skew validation | Owner thresholds |
| 13 | Drift detection and challenger retraining, validated against no-retrain and scheduled retrain | Must beat scheduled retrain |
| 14 | Control plane with persistent halt and approval records | Security review |
| 15 | Dashboard: approvals, risk, model management, STOP TRADING | Owner acceptance |
| 16 | Extended paper operation and monitoring | Elapsed evidence |
| 17 | Pre-live audit and owner decision; real money starts small | Independent reviewer audit, owner approval |

The old LLM and news phases (old 14–15) are dropped from the critical path; the owner can
re-add them later.

## 9. Implementation order after approval

> **Superseded by docs/decisions/001** (see section 8 note above).

1. `InstrumentSpec` and the per-asset-class registry (no I/O).
2. Binance archive downloader and parser (ms/µs), raw cache, manifest v3, resampling; offline
   fixtures first, then one month of real data after the license check.
3. Dukascopy downloader with the rate limiter, raw cache, `.bi5` decoder verified against known
   quotes, bid/ask/mid bars, tick-gap calendar report.
4. Ledger v2 and cost/carry models with the test suite in 2.4; port suites v2 and random entry to
   ledger v2 (long and short).
5. Detectors in the order of 6.2, with export after each one, then the owner's visual check.
6. Model (a) experiments with the edge gate.

## 10. Risks

- Free sources may change layout, rate limits or terms; Dukascopy access is unofficial.
- Historical spreads and swaps differ from the eventual broker (train–serve skew); swap history
  is not freely available (ASSUMPTION-based carry scenarios).
- Concept definitions differ between educators and indicators; without the owner's Pine Script,
  detectors stay ASSUMPTION.
- Swing and structure concepts have confirmation lag; careless use creates look-ahead.
- Many detector parameters and model variants inflate the trial count; DSR and the experiment log
  must count all of them.
- Intrabar fill ambiguity can overstate SMC strategies; the worst-case ordering costs realism.
- Data volume: tick history for three OTC instruments over many years is large (exact size TO
  VERIFY on the first month) and disk-bound.
- CNN training on CPU may be slow.
- Joblib/pickle artifacts (audit B-3): any loader must verify recorded SHA256 hashes, or use
  non-executable formats.
- Pinned lock without hashes (audit C-5): consider a hashed lock once CI runs.

## 11. Open questions for the owner

1. **Q1** BTCUSDT/ETHUSDT: spot (long only, or margin borrowing for shorts) or USDⓈ-M perpetuals
   (shorts and funding)?
2. **Q2** Which FX/gold broker and account type (spread-only or commission; MT5 or another API)?
   This sets swaps, sessions and contract sizes.
3. **Q3** Commission and swap assumptions until a broker is chosen: acceptable defaults?
4. **Q4** TradingView settings used for comparison: chart time zone, session/day boundary, and
   bid or mid feed for FX?
5. **Q5** History depth per instrument (for example from 2018 for crypto, 2010 for FX)?
6. **Q6** Train–serve skew: comparison period and acceptance thresholds.
7. **Q7** Label definition for model (a): direction over N bars, or a rule-based trade outcome
   with stop and target?
8. **Q8** SMT pairs (for example BTC/ETH; for FX, which correlated instrument, such as a dollar
   index proxy that is not among the five instruments)?
9. **Q9** Should the export include a generated Pine Script overlay?
10. **Q10** Compute budget for the CNN (CPU only, or a local GPU)?
11. **Q11** Pine Script files for TTrades definitions: when can they be provided?

# Project Vision

Owner decision of 2026-10-18 (Asia/Jakarta). This document is the primary reference and
supersedes older repository assumptions where they conflict. The owner's original wording was in
Indonesian; this is a faithful English record.

> **Superseded by docs/decisions/001** (2026-10-19), in part: sections 1–4 and 8 and the open
> question on Pine Script no longer describe the current direction. The core is now the
> mentor's rule-based setup (`docs/setup-spec.md`) on XAUUSD, then US30, at 4H/1H/5M; ML comes
> later only as a filter (meta-labeling) and concept detector. Sections 5–7 remain valid.
> Kept unchanged below as the historical record.

## 1. Purpose

> **Superseded by docs/decisions/001**: the mentor's rule-based setup is the primary model,
> not an AI model. The real-money condition (explicit owner approval) still applies.

Build the owner's own AI model that analyzes charts and doubles as a learning tool, especially
for SMC/ICT concepts as taught by TTrades. A strategy may trade real money **if and only if** the
owner has explicitly approved it.

## 2. Models (built in order)

> **Superseded by docs/decisions/001**: the current phase is a rule-based backtester without
> ML. ML returns later only as a filter (meta-labeling) and concept detector; the CNN (b) and
> fusion (c) are deferred to experiments after a numeric baseline exists.

**(a) Core: rule-based concept detectors on OHLCV.** FVG, MSS/BMS, CISD, swing HH/HL/LH/LL,
PDH/PDL/PWH/PWL and SMT divergence become numeric features, together with the existing
technical features, for an ML model. Every signal must be explainable: which concept triggered
it, and on which bar.

- Concept definitions follow TTrades, using the owner's Pine Script files (not yet provided).
  Each implemented definition is marked **CONFIRMED** (matches the owner's script) or
  **ASSUMPTION** (inferred, awaiting owner confirmation).
- Detector output must be exportable (timestamp plus concept type) so the owner can compare it
  visually with their TradingView indicator.

**(b) Computer vision (CNN)** on chart images **rendered by this project** from cached OHLCV, with
a window ending at bar `t` (never screenshots). Evaluated as an ablation: kept only if it beats
(a) on the same data and test periods.

**(c) Fusion of (a) and (b)**, only if (b) is shown to add value.

## 3. Instruments and timeframes

> **Superseded by docs/decisions/001**: XAUUSD first, then US30; timeframes 4H (bias), 1H
> (context) and 5M (execution), all resampled from one 5M source. The equity testbed statement
> still holds.

- Instruments: BTCUSDT, ETHUSDT, EURUSD, USDJPY, XAUUSD.
- Timeframes: 1h and 4h primary; daily for bias and context. Ask the owner before adding any
  other timeframe.
- US equities are no longer a target. The equity pipeline is frozen as an infrastructure
  regression testbed. Asset-agnostic infrastructure steps (calendar guard, versioned cache,
  performance, baselines) are validated on the existing equity data. Equity PIT-1 is cancelled.

## 4. Data

> **Superseded by docs/decisions/001** for the current phase: input is a 5M OHLCV CSV from one
> broker/source used consistently (see `docs/setup-spec.md` section 2). Binance and Dukascopy are
> not used for now. Closed candles only, tick volume and the TradingView restriction still apply.

- Historical (training/backtest), free first: Binance public data (`data.binance.vision`) for
  crypto; Dukascopy for FX and gold (bid and ask separately). Verify each source's license terms.
  Paid sources may be proposed with a cost estimate; the owner decides.
- Dukascopy has no official public API: use a conservative rate limit and a local cache, and
  never commit raw data (it must be covered by `.gitignore`).
- The Binance parser must handle millisecond timestamps (before 2025) and microsecond
  timestamps (since 2025-01-01).
- Live (later): Binance kline WebSocket, processing only klines flagged closed, plus REST for
  backfill; FX and gold through the API of the broker used for execution (for example MT5).
- Required by design:
  - only closed candles enter features;
  - a consistent FX price choice (bid or mid), with the spread modeled as a cost;
  - 1h→4h/daily resampling follows an explicit "day" boundary, configurable per asset class
    (00:00 UTC / 17:00 New York / midnight New York), because it changes PDH/PDL;
  - FX and gold volume is tick volume;
  - a train–serve skew validation plan (training data vs live broker data for the same period).
- TradingView is not a model data source (no official API; scraping is prohibited). It is used
  only for the owner's visual validation.

## 5. Adaptive behavior

> Still valid and confirmed by docs/decisions/001; not implemented in the current phase.

Adaptive means retraining triggered by **statistically significant** performance degradation,
not by a single losing trade. Use drift detection (CUSUM, Page-Hinkley, ADWIN, or a percentile
threshold against the random-entry distribution) with a minimum sample size and a cooldown.
The retraining policy is validated walk-forward against (1) no retraining and (2) scheduled
retraining. If it does not beat scheduled retraining, it is not used.

## 6. Human approval gate

- Retraining only produces a CHALLENGER, never a live model.
- Every version that trades needs a recorded owner approval: model version, data hash, date,
  and the comparison report against the champion.
- Minimum checklist before the owner can approve: pass the out-of-sample edge gate (below),
  a passed paper-trading period, then real money starting small.
- **Edge gate (owner correction, 2026-10-18):** on a target instrument, walk-forward and out of
  sample, a strategy's Sharpe must rank above the 95th percentile of its matched random-entry
  distribution AND its Deflated Sharpe Ratio must be at least 0.95. Both are required. A high
  DSR without beating random entry indicates exposure to, or drift of, the universe, not skill.
- The risk engine (later) must compute aggregated USD exposure across instruments.

## 7. Research discipline

- Gate before adaptive mechanisms (Phase 6+): at least one strategy must pass the edge gate of
  section 6 (random-entry Sharpe percentile > 95 AND DSR ≥ 0.95, walk-forward out of sample) on
  a target instrument. If none does, the next focus is signal research, not adaptive systems.
- Keep an experiment log of ALL attempts (strategy, variant, parameters), including failures.
  Report the Deflated Sharpe Ratio alongside the ordinary Sharpe ratio.
- Evaluate relative to buy-and-hold of the same asset and the random-entry distribution; test
  both long and short.

## 8. Approved work order (2026-10-18)

> **Superseded by docs/decisions/001** for future work: Steps 0–8 are complete; the next work
> order is spec → loader → detectors → state machine → backtest engine → report.

Execution order: 0, 1, 2, 4, 3, then an owner checkpoint, then 5, 6, 7, 8. Step numbers follow
`AUDIT.md` section 4.

- **Step 0:** model-agnostic `AGENTS.md`, `CLAUDE.md` importing it, neutral reviewer/owner
  roles, this document.
- **Step 1:** closed-candle guard based on a replaceable per-asset-class market calendar.
- **Step 2:** no-overwrite, versioned cache with manifest v2 (retrieval time, request range,
  raw events).
- **Step 4 (before 3):** performance work with equivalence tests against v1 and timings.
- **Step 3:** baselines v2: single-asset hold, equal-weight benchmark, 10% rebalance band,
  random-entry distribution (200+ seeds) with percentiles, round-trip metrics; asset-agnostic.
  **Owner checkpoint after this step.**
- **Steps 5–6:** code cleanup, then documentation fixes (including roadmap alignment).
- **Step 7:** local CI workflow (ruff, mypy, pytest) and gitleaks; push awaits owner permission.
- **Step 8:** design document (no implementation) replacing PIT-1/Phase 6: asset-class
  abstraction (calendars, day boundaries, data sources, cost models: per-session spread,
  swap/rollover, maker/taker fees, funding rates), historical and live pipelines for the five
  instruments, train–serve skew validation, detector implementation order, model plan
  (a)→(b)→(c), revised roadmap for phases 6–17, risks and open questions.

Answered audit questions: Q2/Q11 → section 3; Q3 → PIT-1 cancelled, replaced by Step 8;
Q5 → the five instruments, free data first; Q7 → Step 0; Q8 → "Astra" was the name used for the
previous ChatGPT model; Q10 → PostgreSQL stays dormant.

## Open questions

- Resolved 2026-10-18: the original "Deflated Sharpe Ratio > 0" is corrected to DSR ≥ 0.95,
  combined with the random-entry percentile requirement (section 6).
- TTrades concept definitions: awaiting the owner's Pine Script files. **Superseded by
  docs/decisions/001**: the definitions are now the owner's written setup in
  `docs/setup-spec.md`.

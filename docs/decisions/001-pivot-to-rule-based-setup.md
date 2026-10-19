# 001 — Pivot to the mentor's rule-based setup

- Date: 2026-10-19 (Asia/Jakarta)
- Status: **Accepted** (owner decision)
- Decided by: owner. Recorded by: implementing agent.
- Supersedes (in part): `docs/VISION.md` sections 1–4 and 8, `docs/DESIGN_STEP8.md` sections
  1.2, 3, 6.2, 7, 8 and 9, the proposed roadmap in `docs/ROADMAP.md`. Each superseded section
  carries the note "Superseded by docs/decisions/001"; nothing was deleted.
- Specification: `docs/setup-spec.md` (source of truth for the rule-based code).

The owner's original wording was in Indonesian; this is a faithful English record.

## Context

`VISION.md` (2026-10-18) made an ML model the core of the system: SMC/ICT concept detectors
as features for ML, followed by a chart-image CNN and a fusion model, on five instruments
(BTCUSDT, ETHUSDT, EURUSD, USDJPY, XAUUSD) at 1h/4h, with Binance and Dukascopy as data
sources. `DESIGN_STEP8.md` designed the data pipelines, ledger v2 and detector plan for that
direction. None of it was implemented.

On 2026-10-19 the owner changed the direction: the core of the system is now the owner's
trading mentor's setup, codified as explicit rules.

## What changes

| Previous plan | New decision |
|---|---|
| An AI model is the core of the analysis | The mentor's setup (rule-based) is the primary model. ML comes later, only as a filter (meta-labeling) and as a concept detector |
| "Adaptive" = retrain after every failed analysis | Retrain only when performance drops significantly in a statistical sense (a rolling metric outside its normal range). Not implemented in this phase |
| A chart-image (CV) model as a main component | Deferred; only an experiment after a numeric baseline exists |
| Many instruments at once (BTC, ETH, FX, gold) | Start with one instrument (XAUUSD), then US30 |
| Manual approval before any live trade | **Unchanged** |

Consequences for scope:

- **Current phase:** a rule-based, event-driven backtester for the setup in
  `docs/setup-spec.md`. **No ML.**
- **Timeframes:** 4H (bias), 1H (context), 5M (execution), all resampled from one 5M source.
  This adds 5M, which `VISION.md` section 3 did not list (owner-approved here).
- **Instruments:** XAUUSD first, then US30. US30 was not among the five `VISION.md` instruments
  (owner-approved here). BTCUSDT, ETHUSDT, EURUSD and USDJPY are no longer in scope.
- **Data:** a 5M OHLCV CSV from **one** broker/source used consistently, because CFD prices
  differ between brokers by tens of points. The Binance and Dukascopy pipelines of
  `DESIGN_STEP8.md` section 3 are not built for now. Volume is tick volume and is never a
  required feature.
- **Dependencies:** minimal (pandas, numpy, pytest, all already in the lock). No third-party
  backtest framework, so the setup logic stays transparent.
- **Order of work:** spec → loader → detectors with tests → state machine → backtest engine →
  report, with the owner reviewing each stage.

## Why

Reasons stated by the owner:

- The chart-image model waits until a numeric baseline exists to compare against.
- One instrument first, before adding a second.
- A single consistent data source, because CFD prices differ between brokers.
- No third-party backtest framework, so that the setup logic stays transparent.
- Retraining after every losing analysis reacts to noise; retraining is triggered only by a
  statistically significant degradation.

The owner did not state further reasons for making the mentor's setup the primary model.
**Unknown** — the owner may add them here.

## What stays the same

- `RULES.md` in full, including: paper-only operation, no orders to any exchange or broker,
  human-only promotion, challenger-only retraining (rule 15), recorded owner approval before a
  version trades (rule 16), closed candles only (rule 18), and the **edge gate** (rule 17).
  A rule-based setup is a strategy, so no result is presented as edge unless it passes rule 17.
- The manual approval gate before any live trade (`VISION.md` section 6).
- `VISION.md` section 5 (statistically triggered retraining) and section 7 (research discipline,
  experiment log of every attempt) remain valid; section 5 is not implemented in this phase.
- Published results and versions stay immutable; the frozen US-equity testbed, the v1/v2
  baselines and the existing ledger are not changed.
- Workflow rules in `AGENTS.md`: plan approval before code, tests first, small local commits,
  no push without permission, Indonesian communication with the owner.

## Follow-up decisions (2026-10-19, same day)

- Data source: Dukascopy XAUUSD 5M, **bid** prices, timestamps in UTC, supplied by the owner as a
  CSV in the root `data/` directory. No downloader is built.
- 1H/4H candles follow the TradingView forex/metals grid anchored at 17:00 America/New_York
  (a parameter), verified against 4H OHLC values the owner copies from TradingView.
- Incomplete higher-timeframe candles (beyond the expected closures of the metals calendar) are
  flagged and must never produce signals.
- Holdout: the last 25% of the data, untouched during development and tuning. Walk-forward:
  6-month train, 2-month test, rolling.
- Reports are in R. A random-entry baseline with identical exit rules (SL, TP, BE and
  cancellations) is the edge comparison. Until a final decision on `RULES.md` rule 17, every
  report states that it is not an edge-gate evaluation.
- Prices are float64; every price comparison in trading logic (fill, SL, TP) uses an epsilon
  tolerance, never exact equality.
- `CLAUDE.md` is local only (git-ignored, never published). The direction summary for every
  agent is in `AGENTS.md` ("Current direction") and in this record.

Details are in `docs/setup-spec.md` (SQ-1 to SQ-4 and SQ-22).

## Open points created by this decision

- `RULES.md` rule 17 is defined on Sharpe against a matched random-entry distribution, while
  the setup's report is defined in R multiples. How the edge gate is computed for a per-trade,
  R-based strategy must be specified before any result can be called edge (see
  `docs/setup-spec.md`, open questions).
- `DESIGN_STEP8.md` open questions Q1, Q5, Q8 and Q10 (crypto, history depth, SMT pairs, CNN
  compute) are moot for now. Q2–Q4 (broker, costs, TradingView settings) become questions about
  the single XAUUSD/US30 source.
- `RULES.md` rule 14 refers to the Step 8 data-foundation milestone as the prerequisite for
  production-valid ML evaluation. ML is out of scope in this phase; the prerequisite for the
  later ML phase needs to be restated against the new data source.

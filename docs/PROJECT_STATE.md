# Project State

Last updated: 2026-10-22 (Asia/Jakarta)

## Current phase

**Rule-based backtester for the mentor's setup, no ML** (`docs/decisions/001`). All six stages
are done (spec v0.9, data, detectors, state machine, engine, in-sample report). The in-sample
report (`reports/xauusd_in_sample_2026-10-20.md`) shows a negative expectancy after costs for all
four pre-registered configurations, no advantage over random entry and no value from tuning. The
holdout (from 2025-02-12) is closed and pre-registered (R-V8). Data: HistData.com XAUUSD M1 bid
2021-01 to 2026-10-16. On 2026-10-20 the owner postponed the next step: no holdout run and no
rule change until the owner decides (`docs/NEXT_SESSION.md`). Every commit up to `235f698` is
on `origin/main`; later commits are local.

> **Superseded by docs/decisions/001**: the paragraph below describes the state before the
> pivot. The Step 8 design is no longer awaiting approval, and the five-instrument target no
> longer applies.

Post-audit remediation (owner-approved plan in `VISION.md` section 8), after verified Phase 5
RESEARCH_ONLY engineering. Step 0 (model-agnostic agent rules, owner vision record), Step 1 (closed-candle guard on
replaceable market calendars) Step 2 (versioned, never-overwritten cache with manifest v2), Step 4 (backtest performance,
6.0x faster with a byte-identical v1 report) and Step 3 (baseline suite v2 with matched
random-entry distributions; see `BASELINES_V2.md`) are done. The owner approved continuing on
2026-10-18; Steps 5 (code cleanup), 6 (documentation
aligned with code), 7 (local CI workflow and gitleaks; not pushed) and 8 (design document
`DESIGN_STEP8.md`, not implemented) are done. Owner checkpoint: waiting for approval of the
design and answers to its open questions.
The target is now BTCUSDT, ETHUSDT, EURUSD, USDJPY and XAUUSD at 1h/4h (see `VISION.md`). The
US-equity pipeline and cache are a frozen infrastructure regression testbed. Equity PIT-1 is
cancelled; production-valid ML evaluation remains blocked (no trusted verifier).

## Repository and remote

- Local repository boundary: this project directory's isolated `.git` repository.
- Parent repository: unrelated and intentionally untouched.
- Remote: `origin` -> private GitHub repository
  `HanifMahendra/SelfImprovingAiTradingAgent`.
- Milestone policy: commit locally in small verified steps; push only with the owner's
  explicit permission; never include secrets, local databases, caches, raw market data,
  environments, logs, or model binaries.

## Completed milestones

- Phase 0 repository structure, typed configuration, structured logging, tests, scripts,
  PostgreSQL/Alembic foundation, and documentation.
- Phase 1 normalized daily OHLCV ingestion, validation, duplicate handling, UTC
  normalization, gap reporting, adjustment provenance, provider abstraction, Stooq
  adapter, and checksummed local cache.
- Phase 2 causal (prefix-only) close-bar returns, rolling returns, SMA distance, momentum, RSI,
  MACD, ATR, rolling volatility, and volume-change features.
- Phase 3 specification and prescribed accounting/execution review, immutable Decimal ledger,
  next-observed-open engine, incremental fill replay protection, cost basis/PnL accounting,
  causal OHLCV callbacks, open/close valuation snapshots, and explicit performance metrics.
- Phase 4 buy-and-hold, momentum, mean-reversion and trend baselines; versioned comparison
  CLI and complete local JSON audit export. Full 2018–2026 eight-symbol comparison passed.
- Phase 5 code-enforced dataset tiers, legacy-cache research classification, protected-use
  rejection, fixed causal feature/label interfaces, purged whole-session folds, train-only
  Logistic Regression / Random Forest / XGBoost, diagnostic metrics and hashed local artifacts.
  Twelve full-cache research fits passed; no model selection or production authorization.
- Narrow Phase 0 repair: actual `.env.example` loading now reaches the comma-separated
  universe validator instead of failing premature JSON decoding; regression test added.

## Implemented architecture

```text
Yahoo/Stooq/local CSV -> normalizer/validator -> closed-candle guard (market calendars)
  -> new never-overwritten v2 snapshot (legacy v1 cache read-only)
                                             -> causal (prefix-only) feature engine
PostgreSQL schema <- Alembic migrations (dormant by owner decision; no code reads/writes it)
Validated adjusted OHLCV -> causal strategy callback -> fixed-quantity next-open orders
  -> immutable offline ledger -> open/close snapshots -> metrics
Checksummed RESEARCH_ONLY cache -> fixed features/labels -> purged expanding folds
  -> train-only research models -> research predictions/diagnostics/artifacts
Dataset evidence -> central use guard -> protected purposes denied (PIT-1 incomplete)
```

## Active strategies / models / policies

Available offline strategies: buy_hold-v1, momentum-v1, mean_reversion-v1, trend-v1 (suite v1);
spy_hold-v1, equal_weight-v1, momentum/mean_reversion/trend-v2 and the random_entry-v1 null model
(suite v2). None beats its matched random-entry distribution on the equity testbed.
Active production strategy/model/policy: none. No broker or production runtime exists.
Local research models: Logistic Regression, Random Forest and XGBoost, four folds each.
Their wrappers retain RESEARCH_ONLY lineage, fixed schema and promotion denial. No champion.

## Database migration state

- Head: `0001_market_data`
- Tables: `ingestion_runs`, `market_bars`
- Local database upgrade requires operator-provided local database credentials.

## Test status

- Ruff: passed.
- Mypy strict mode: passed for 61 source files.
- Pytest: 357 passed; total measured coverage 96%; governance 100%, cache 98% (the POSIX
  hard-link branch cannot run on Windows); mentor loader, prices and instruments 100%,
  resample 98% (two defensive guards unreachable with validated input).
- Mentor stage 2: column/timezone/offset/DST/grid/duplicate/order/OHLC validation, gap
  classification against the metals calendar, closed-window fillers dropped and moving bars
  rejected (R-D5a), the 17:00 New York 4H
  grid in winter, summer and across the DST change, the owner's three TradingView candle
  open times, a complete week-opening candle, completeness flags, missing buckets,
  future-mutation invariance of closed candles, the TradingView comparison and both CLI
  commands. Performance on five synthetic years (358,224 bars): load 3.0 s, 1H+4H resample 1.6 s.
- Closed-candle guard: XNYS sessions/early closes, 24/7, FX and metals weekly schedules,
  DST-aware day boundaries and an in-progress-session ingestion regression test pass.
- Phase 3: hand-calculated partial/full exits, costs, gap rejection, duplicate and conflicting
  fills, temporal mutation, missing marks/panels, seeded 250-transition conservation/replay,
  independent return/volatility/Sharpe/Sortino/turnover/drawdown oracles all pass.
- Temporal mutation test: passed exactly (future OHLCV changes do not alter past features).
- Alembic: head `0001_market_data`; offline PostgreSQL DDL generation passed.
- Live provider smoke test: 8 symbols, 17,448 bars from 2018-01-02 through 2026-09-04.
- Full-universe feature smoke test: 17 features, zero infinite values, complete latest rows.
- Full baseline simulation: all four strategies, 17,448 bars, 2,181 sessions, zero rejected
  orders. Complete ~64 MiB audit under ignored `artifacts/research/`; results and input hash
  recorded in `PHASE4_BASELINES.md`.
- Phase 4 regression tests: warm-up, signal/exit timing, repeatability, callback isolation,
  JSON audit round trip, CLI cache ingestion and no-overwrite behavior. Total-loss metrics
  also tested as an absorbing zero-equity state.
- Phase 5: temporal/future-mutation, label boundary/purge, train-only scaling, deterministic
  model fits, label-blind inference, missing/duplicate/naive prediction times, metric oracles,
  failed-run persistence, serialization and all nine protected-use denial tests pass.
- Historical ML: 12/12 runs succeeded; 24/24 artifact hashes matched; 17,448 input rows;
  existing cache bytes unchanged. See `PHASE5_RESULTS.md` for counts, identities and commands.
- Exact dependency lock updated; installed environment passes `pip check`.

## Broker mode and safety state

- Broker mode: `PAPER`
- Trading halted by default: `true` (reserved setting; no trading code path reads it yet)
- No broker or order submission implementation exists.

## Known issues and unresolved risks

- Free public adapters have no availability SLA. Stooq currently returns a browser
  challenge; Yahoo chart JSON is the working default and local CSV is the fallback.
- Gap detection still uses weekdays, not the new market calendars, so holidays can be reported.
- Database migration has not been exercised against a user-configured PostgreSQL database.
- Prescribed Phase 3 internal review completed; see `PHASE3_SPEC.md`. Operational broker
  concurrency, persistence and restart recovery remain unimplemented.
- Current adjusted caches lack corporate-action history and point-in-time vintages. All
  backtest results are synthetic research and explicitly ineligible for production validation.
- The same restriction is now enforced in the ML API and CLI. POINT_IN_TIME_CERTIFIED is
  reserved: no trusted verifier exists yet, so even claimed certification cannot authorize
  a protected workflow. Future endpoints must call the central guard before side effects.
- Five-session overlapping labels, correlated symbols and survivor-selected universe prevent
  independent-performance claims. Research choices cannot silently become a production
  protocol. 2025+ was inspected in Phase 4 and is not an untouched holdout.
- Same-session exchange-calendar gaps, survivorship bias and unmodeled intraday liquidity
  prevent interpreting these results as executable historical performance.
- The immutable ledger now uses a cached fill index; the full four-baseline comparison takes
  about 19 s. This research ledger is still not a high-throughput broker ledger.

## Next planned milestone

Owner plan of 2026-10-22: documentation cleanup, the holdout pre-registration check inside
`run_backtest` itself, then 15 random detector samples with charts for the owner to check with
Yakitori (decision b). The broker cost question (decision c) is postponed; the holdout stays
closed. Pushing the prepared CI workflow needs the owner's permission.

> **Superseded** (stages 2 and 3 are done): "Run `sia mentor-load` on the owner's Dukascopy
> XAUUSD CSV and `sia mentor-verify-htf` on the owner's TradingView 4H OHLC values; then stage
> 3: detectors with tests, after the owner answers SQ-5 to SQ-12."

> **Superseded by docs/decisions/001**: "Owner review of `DESIGN_STEP8.md`. After approval, the
> design's section 9 order applies: instrument specs, Binance pipeline, Dukascopy pipeline,
> ledger v2, detectors, model (a)."

## Decisions requiring user input

- PostgreSQL stays dormant until the owner decides otherwise.
- Open in `docs/setup-spec.md`: SQ-22 (final edge-gate form, before any edge claim) and SQ-28
  (US30 source). Everything else is answered; the agent's technical decisions are listed for
  review in the spec's section 12 (PROVISIONAL).
- Yakitori's answers to YQ-1 to YQ-5 (spec section 11; YQ-3 decides rule c, which in sample
  cancels more orders than fill; YQ-4 decides the break-even rule, about 38% of the trades;
  YQ-5 decides whether the CISD must follow the Shift, which only 43 of 573 placed orders do).
- Review of the in-sample report and the next step (holdout run of the four pre-registered
  configurations, or changes first; any change needs a new pre-registration).
- Before any push: the owner reviews `git grep -i claude` and the full messages of every commit
  to be pushed; no co-author trailer or Claude/Claude Code attribution is allowed.
- TTrades concept definitions (the owner's Pine Script files) before detector work.
  **Superseded by docs/decisions/001**: the definitions are now `docs/setup-spec.md`.

## Required reviewer checkpoints

Phase 3 accounting/execution review was completed internally by the implementing agent,
including a second pass and adversarial tests. This is not an independent external review or live approval.
Future required reviews include temporal ML evaluation, RL environment/reward semantics,
operational execution idempotency, self-improvement promotion, and the pre-live audit.
Phase 5's resolved scope and internal temporal/eligibility second pass are recorded in
`PHASE5_ENTRY_REVIEW.md` and `PHASE5_METHODOLOGY.md`. This is not an independent external
reviewer audit or provenance certification. PIT-1 requires independent as-of reconstruction
review before production-valid evaluation; no research score removes that requirement.

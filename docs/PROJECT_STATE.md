# Project State

Last updated: 2026-09-06 (Asia/Jakarta)

## Current phase

Phase 4 — Deterministic Baselines (verified within synthetic research scope).
Phase 5 entry review reached a data-methodology scope decision; training has not begun.

## Repository and remote

- Local repository boundary: this project directory's isolated `.git` repository.
- Parent repository: unrelated and intentionally untouched.
- Remote: `origin` -> private GitHub repository
  `HanifMahendra/SelfImprovingAiTradingAgent`.
- Milestone policy: commit and push only verified phase boundaries; never include secrets,
  local databases, caches, environments, logs, or model binaries.

## Completed milestones

- Phase 0 repository structure, typed configuration, structured logging, tests, scripts,
  PostgreSQL/Alembic foundation, and documentation.
- Phase 1 normalized daily OHLCV ingestion, validation, duplicate handling, UTC
  normalization, gap reporting, adjustment provenance, provider abstraction, Stooq
  adapter, and checksummed local cache.
- Phase 2 close-bar point-in-time returns, rolling returns, SMA distance, momentum, RSI,
  MACD, ATR, rolling volatility, and volume-change features.
- Phase 3 specification and prescribed accounting/execution review, immutable Decimal ledger,
  next-observed-open engine, incremental fill replay protection, cost basis/PnL accounting,
  causal OHLCV callbacks, open/close valuation snapshots, and explicit performance metrics.
- Phase 4 buy-and-hold, momentum, mean-reversion and trend baselines; versioned comparison
  CLI and complete local JSON audit export. Full 2018–2026 eight-symbol comparison passed.
- Narrow Phase 0 repair: actual `.env.example` loading now reaches the comma-separated
  universe validator instead of failing premature JSON decoding; regression test added.

## Implemented architecture

```text
Yahoo/Stooq/local CSV -> normalizer/validator -> checksummed local cache
                                             -> point-in-time feature engine
PostgreSQL schema <- Alembic migrations (operational persistence foundation)
Validated adjusted OHLCV -> causal strategy callback -> fixed-quantity next-open orders
  -> immutable offline ledger -> open/close snapshots -> metrics
```

## Active strategies / models / policies

Available offline strategies: buy_hold-v1, momentum-v1, mean_reversion-v1, trend-v1.
Active production strategy/model/policy: none. No broker or production runtime exists.

## Database migration state

- Head: `0001_market_data`
- Tables: `ingestion_runs`, `market_bars`
- Local database upgrade requires operator-provided local database credentials.

## Test status

- Ruff: passed.
- Mypy strict mode: passed for 22 source files.
- Pytest: 72 passed; total measured coverage 89%; accounting 97%, engine 95%, metrics 96%.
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

## Broker mode and safety state

- Broker mode: `PAPER`
- Trading halted by default: `true`
- No broker or order submission implementation exists.

## Known issues and unresolved risks

- Free public adapters have no availability SLA. Stooq currently returns a browser
  challenge; Yahoo chart JSON is the working default and local CSV is the fallback.
- Gap detection uses weekdays, not an exchange calendar, so holidays can be reported.
- Database migration has not been exercised against a user-configured PostgreSQL database.
- Prescribed Phase 3 internal review completed; see `PHASE3_SPEC.md`. Operational broker
  concurrency, persistence and restart recovery remain unimplemented.
- Current adjusted caches lack corporate-action history and point-in-time vintages. All
  backtest results are synthetic research and explicitly ineligible for production validation.
- Same-session exchange-calendar gaps, survivorship bias and unmodeled intraday liquidity
  prevent interpreting these results as executable historical performance.
- The immutable ledger scans its fill history for identity/quantity checks. Full multi-year
  comparisons take minutes; this simple research design is not a high-throughput broker ledger.

## Next planned milestone

Phase 5 — after settling the scope in `PHASE5_ENTRY_REVIEW.md`, complete the prescribed
leakage/walk-forward review, then implement Logistic Regression, Random Forest and XGBoost
under the agreed data contract. Follow `ROADMAP.md` for later phases and review gates.

## Decisions requiring user input

- A local PostgreSQL password/database is needed only when database integration testing begins.
- Phase 5 methodology: explicitly research-only ML on the existing adjusted cache, or a
  material extension of Phase 1 for verifiable as-of data/actions/universe coverage first.
  The current cache cannot meet a provenance-verified validation claim; this is the reason
  for stopping at the scope gate, not a request to approve ordinary next-phase coding.

## Astra review recommendations

Phase 3 accounting/execution review completed in-session, including a second pass and
adversarial tests. This is not an independent external review or live approval.
Future required reviews include temporal ML evaluation, RL environment/reward semantics,
operational execution idempotency, self-improvement promotion, and the pre-live audit.
The concrete next review brief is `PHASE5_ENTRY_REVIEW.md`; no training or promotion has
been performed before resolving its data-contract issue.

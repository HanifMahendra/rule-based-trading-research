# Project State

Last updated: 2026-09-07 (Asia/Jakarta)

## Current phase

Phase 5 — Supervised ML (verified RESEARCH_ONLY engineering).
The operator explicitly resolved the adjusted-cache scope gate on 2026-09-07.
Production-valid ML evaluation remains blocked by mandatory provenance milestone PIT-1.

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
- Phase 5 code-enforced dataset tiers, legacy-cache research classification, protected-use
  rejection, fixed causal feature/label interfaces, purged whole-session folds, train-only
  Logistic Regression / Random Forest / XGBoost, diagnostic metrics and hashed local artifacts.
  Twelve full-cache research fits passed; no model selection or production authorization.
- Narrow Phase 0 repair: actual `.env.example` loading now reaches the comma-separated
  universe validator instead of failing premature JSON decoding; regression test added.

## Implemented architecture

```text
Yahoo/Stooq/local CSV -> normalizer/validator -> checksummed local cache
                                             -> point-in-time feature engine
PostgreSQL schema <- Alembic migrations (operational persistence foundation)
Validated adjusted OHLCV -> causal strategy callback -> fixed-quantity next-open orders
  -> immutable offline ledger -> open/close snapshots -> metrics
Checksummed RESEARCH_ONLY cache -> fixed features/labels -> purged expanding folds
  -> train-only research models -> research predictions/diagnostics/artifacts
Dataset evidence -> central use guard -> protected purposes denied (PIT-1 incomplete)
```

## Active strategies / models / policies

Available offline strategies: buy_hold-v1, momentum-v1, mean_reversion-v1, trend-v1.
Active production strategy/model/policy: none. No broker or production runtime exists.
Local research models: Logistic Regression, Random Forest and XGBoost, four folds each.
Their wrappers retain RESEARCH_ONLY lineage, fixed schema and promotion denial. No champion.

## Database migration state

- Head: `0001_market_data`
- Tables: `ingestion_runs`, `market_bars`
- Local database upgrade requires operator-provided local database credentials.

## Test status

- Ruff: passed.
- Mypy strict mode: passed for 28 source files.
- Pytest: 119 passed; total measured coverage 91%; governance and cache 100%.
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
- The same restriction is now enforced in the ML API and CLI. POINT_IN_TIME_CERTIFIED is
  reserved: no trusted verifier exists yet, so even claimed certification cannot authorize
  a protected workflow. Future endpoints must call the central guard before side effects.
- Five-session overlapping labels, correlated symbols and survivor-selected universe prevent
  independent-performance claims. Research choices cannot silently become a production
  protocol. 2025+ was inspected in Phase 4 and is not an untouched holdout.
- Same-session exchange-calendar gaps, survivorship bias and unmodeled intraday liquidity
  prevent interpreting these results as executable historical performance.
- The immutable ledger scans its fill history for identity/quantity checks. Full multi-year
  comparisons take minutes; this simple research design is not a high-throughput broker ledger.

## Next planned milestone

PIT-1 — immutable raw-source snapshots, provider/retrieval metadata, adjustment/action
provenance, content-addressed versions, event vs known-at semantics, reproducible as-of
construction, historical universe coverage and a trusted independently audited verifier.
This milestone precedes any production-valid ML evaluation; current cache remains research
input. No provider, paid service or certification success path has been silently selected.

Phase 6 remains the next functional phase. Its original point-in-time/OOS acceptance
cannot be claimed on this cache. The operator's explicit exception names Phase 5; extending
it to research-only regime detection is a scope decision, not implied production permission.

## Decisions requiring user input

- A local PostgreSQL password/database is needed only when database integration testing begins.
- Phase 5 scope is resolved and its research engineering is complete; no approval is pending
  for that work. Before Phase 6, resolve whether the same research-only exception extends
  to regime detection or prioritize the PIT-1 data-foundation expansion. No current data
  can satisfy the original provenance-valid Phase 6 acceptance criteria.

## Astra review recommendations

Phase 3 accounting/execution review completed in-session, including a second pass and
adversarial tests. This is not an independent external review or live approval.
Future required reviews include temporal ML evaluation, RL environment/reward semantics,
operational execution idempotency, self-improvement promotion, and the pre-live audit.
Phase 5's resolved scope and internal temporal/eligibility second pass are recorded in
`PHASE5_ENTRY_REVIEW.md` and `PHASE5_METHODOLOGY.md`. This is not an independent external
Astra audit or provenance certification. PIT-1 requires independent as-of reconstruction
review before production-valid evaluation; no research score removes that requirement.

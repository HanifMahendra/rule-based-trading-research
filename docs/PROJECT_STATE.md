# Project State

Last updated: 2026-09-05

## Current phase

Phase 2 — Feature Engineering (complete and verified).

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

## Implemented architecture

```text
Yahoo/Stooq/local CSV -> normalizer/validator -> checksummed local cache
                                             -> point-in-time feature engine
PostgreSQL schema <- Alembic migrations (operational persistence foundation)
```

## Active strategies / models / policies

None. Trading intelligence has not been introduced.

## Database migration state

- Head: `0001_market_data`
- Tables: `ingestion_runs`, `market_bars`
- Local database upgrade requires operator-provided local database credentials.

## Test status

- Ruff: passed.
- Mypy strict mode: passed for 16 source files.
- Pytest: 19 passed; total measured coverage 69%.
- Temporal mutation test: passed exactly (future OHLCV changes do not alter past features).
- Alembic: head `0001_market_data`; offline PostgreSQL DDL generation passed.
- Live provider smoke test: 8 symbols, 17,448 bars from 2018-01-02 through 2026-09-04.
- Full-universe feature smoke test: 17 features, zero infinite values, complete latest rows.

## Broker mode and safety state

- Broker mode: `PAPER`
- Trading halted by default: `true`
- No broker or order submission implementation exists.

## Known issues and unresolved risks

- Free public adapters have no availability SLA. Stooq currently returns a browser
  challenge; Yahoo chart JSON is the working default and local CSV is the fallback.
- Gap detection uses weekdays, not an exchange calendar, so holidays can be reported.
- Database migration has not been exercised against a user-configured PostgreSQL database.
- Phase 3 execution timing and portfolio accounting semantics require high-assurance review.

## Next planned milestone

Phase 3 — define and implement backtesting/portfolio-accounting semantics, beginning only
after the required Astra review recommendation is acknowledged or an explicit second-pass
audit path is chosen if Astra is unavailable.

## Decisions requiring user input

- A local PostgreSQL password/database is needed only when database integration testing begins.
- Astra review is recommended before Phase 3 due to the high downstream cost of accounting
  or execution-timing errors.

## Astra review recommendations

**Astra review recommended:** Review next-event execution semantics, fill accounting,
realized/unrealized PnL, costs, turnover, and drawdown invariants before Phase 3 is accepted.

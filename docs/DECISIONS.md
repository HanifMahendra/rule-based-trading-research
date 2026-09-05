# Architecture Decision Log

## 2026-09-06 — Reviewed offline accounting and execution contract

**Context:** Phase 3 must not inherit midnight session labels as real execution timestamps,
double-count costs, or treat retrospectively adjusted prices as raw historical shares.

**Chosen approach:** Implement `PHASE3_SPEC.md` after an internal design second pass: logical
OPEN/CLOSE events, next-observed-open fixed-quantity fills, immutable Decimal ledger,
fee-inclusive average basis, bounded incremental fills with exact replay protection,
complete marks, and explicitly defined research performance metrics.

**Alternatives considered:** Same-close fills; binary float money; automatic gap sizing;
raw-share dividends/splits inferred from cached adjusted prices; immediate broker coupling.

**Reason:** These choices satisfy conservation and temporal invariants with testable semantics
and preserve the existing ingestion/feature architecture. No new dependency or schema is needed.

**Consequences:** The engine requires explicit synthetic-adjusted mode and marks every result
ineligible for production validation. Unlimited opening liquidity, fractional synthetic units,
immediate reuse of sale cash, aligned sessions, zero risk-free return, and 252 observed
periods/year are declared simulation conventions. No operational execution guarantee follows.

**Verification:** 55 tests pass, including partial/full exits, identity-conflict rejection,
exact replay, 250 seeded transitions, future-mutation tests and independent metric oracles.

## 2026-09-05 — Private milestone remote

**Context:** The verified Phase 0–2 state initially existed only in the isolated local
repository. The enclosing parent repository is unrelated and contains user work.

**Chosen approach:** Use a private GitHub repository named
`HanifMahendra/SelfImprovingAiTradingAgent` as `origin`. Commit and push only after phase
acceptance checks pass.

**Alternatives considered:** Keep the project local-only; attach it to the parent remote;
create a public repository.

**Reason:** A private, project-specific remote gives recoverable milestone history without
exposing the work or affecting unrelated parent files.

**Consequences:** Ignore rules are part of the safety boundary. Credentials, local runtime
state, market-data caches, and model binaries must never enter commits.

## 2026-09-05 — Isolated repository and Python packaging

**Context:** The empty project directory was nested inside an unrelated, dirty Git worktree.

**Chosen approach:** Initialize an independent Git repository and use a `src/`-layout
Python 3.12 package managed through `pyproject.toml` and a local virtual environment.

**Alternatives considered:** Reuse the parent worktree; use Docker; use a flat package.

**Reason:** Isolation protects unrelated user files, while native tooling satisfies the
local-first and zero-cost constraints.

**Consequences:** Git commands must run from this directory. Docker is not required.

## 2026-09-05 — PostgreSQL plus deterministic file cache

**Context:** Structured operational state ultimately requires PostgreSQL, while early
research ingestion needs to work without a running database.

**Chosen approach:** Define migration-driven PostgreSQL tables and store normalized daily
bars in checksummed gzip CSV cache artifacts. Database persistence is a later adapter.

**Alternatives considered:** SQLite as a second operational database; Parquet/pyarrow;
database-only ingestion.

**Reason:** This avoids divergent SQL behavior and an unnecessary large dependency while
keeping Phase 1 independently testable.

**Consequences:** Cached CSV is not the future operational source of truth. PostgreSQL is.

## 2026-09-05 — Credential-free sources behind a provider boundary

**Context:** Phase 1 needs a zero-cost, credential-free bootstrap source.

**Chosen approach:** Implement Yahoo chart JSON (default) and Stooq daily CSV behind a
protocol and provider-neutral normalizer/cache. Also support explicit local CSV ingestion.

**Alternatives considered:** Unofficial Yahoo wrappers; API-key-based free tiers.

**Reason:** Both require no secret. Yahoo supplies adjusted close and corporate-action
events; the adapter applies the adjustment ratio to all OHLC values. Provider ambiguity is
retained as metadata rather than silently claiming fully adjusted prices.

**Consequences:** These unofficial endpoints have no availability guarantee. Stooq data is
tagged `provider_adjusted_unverified`; Yahoo data is adjusted consistently but remains
subject to provider corrections. Local CSV remains the reproducible fallback.

## 2026-09-05 — Point-in-time close-bar feature semantics

**Context:** Indicators need a precise information-time contract.

**Chosen approach:** A feature row at `t` uses OHLCV at or before the close of `t`. It is
eligible only for decisions executed after that close. Rolling calculations require full
warm-up windows and leave unavailable values as `NaN`.

**Alternatives considered:** Shift every feature by one row; backfill warm-up values.

**Reason:** This preserves maximum information without look-ahead and makes execution
timing an explicit downstream responsibility.

**Consequences:** Phase 3 backtests must enforce next-event execution.

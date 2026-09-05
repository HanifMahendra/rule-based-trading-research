# Self-Improving AI Trading Agent

A human-supervised, local-first quantitative trading system built around one
non-negotiable rule: **self-improvement does not imply self-deployment**.

The repository currently contains the verified quantitative foundation:

- reproducible Python configuration and PostgreSQL migrations;
- normalized, validated daily OHLCV ingestion with deterministic local caching;
- point-in-time feature engineering with temporal leakage tests.
- reviewed offline backtesting and Decimal portfolio accounting (Phase 3), with
  next-observed-open execution and explicit research metric conventions.
- four versioned deterministic baselines and a complete audit-report CLI (Phase 4).

Broker integration and live execution are not implemented. The configured
broker mode is `PAPER`, and trading starts halted.

## Quick start (Windows PowerShell)

```powershell
./scripts/bootstrap.ps1
Copy-Item .env.example .env
./scripts/check.ps1
```

`requirements-dev.lock` pins the exact environment verified on Windows/Python 3.12;
`pyproject.toml` remains the package's compatible dependency declaration.

PostgreSQL is optional for unit tests and local cached research. To create application
tables, first create an empty local database/user matching `.env`, then run:

```powershell
.venv/Scripts/alembic upgrade head
```

No tables need to be created manually.

## Historical data

Download the configured universe through the credential-free Yahoo chart adapter:

```powershell
.venv/Scripts/sia ingest --start 2018-01-01
```

Or ingest a user-supplied CSV without network access:

```powershell
.venv/Scripts/sia ingest-csv AAPL path/to/aapl.csv --adjustment-status adjusted
```

Required CSV columns are `date, open, high, low, close, volume` (case-insensitive).
Rows are normalized to UTC daily timestamps. Missing sessions are reported, not
fabricated; exact duplicate rows are removed and conflicting duplicates fail.

The Yahoo adapter applies its adjusted-close factor consistently to open, high, low, and
close and records the data as adjusted. Corporate-action event metadata is inspected at
the provider boundary. Yahoo and Stooq are unofficial, zero-cost adapters without an
availability guarantee; neither is an architectural dependency. Stooq currently presents
a browser-verification challenge to programmatic requests and is retained only as an
optional adapter. Local CSV ingestion is the reproducible fallback.

## Repository map

```text
src/trading_agent/       Python package
  market_data/           validation, providers, cache, ingestion
  features/              point-in-time feature calculations
  backtest/              reviewed ledger, execution, metrics, baselines, reports
  db/                    SQLAlchemy metadata
migrations/              Alembic schema history
tests/                   unit and temporal-correctness tests
docs/                    state, decisions, and data contracts
scripts/                 local bootstrap and checks
```

See `docs/PROJECT_STATE.md` for the exact verified milestone and next gate.

The accounting and execution contract, equations, invariants, and review findings are in
`docs/PHASE3_SPEC.md`. Adjusted-price simulations use synthetic units, not real historical
shares; every result is explicitly ineligible for production validation. No broker orders
are submitted by the simulator.

Run the four baseline strategies on the local cache:

```powershell
.venv/Scripts/python -m trading_agent.cli backtest --cache-dir data/cache/daily/yahoo_chart --output artifacts/research/comparison.json --price-mode synthetic_adjusted
```

See `docs/PHASE4_BASELINES.md` for signal rules, assumptions, audit format and the verified
full-universe comparison. Full reports stay local and refuse overwrite. The Phase 5 data-
methodology scope decision and proposed evaluation contract are in `docs/PHASE5_ENTRY_REVIEW.md`.

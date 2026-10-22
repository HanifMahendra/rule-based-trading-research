# Self-Improving AI Trading Agent

A human-supervised, local-first quantitative trading system built around one
non-negotiable rule: **self-improvement does not imply self-deployment**.

The current direction (`docs/VISION.md`, 2026-10-18) targets explainable SMC/ICT concept
detectors and ML on BTCUSDT, ETHUSDT, EURUSD, USDJPY and XAUUSD at 1h/4h. None of that is
implemented yet. The US-equity pipeline below is a frozen infrastructure regression testbed.

> **Superseded by docs/decisions/001** (2026-10-19): the current direction is the owner's
> mentor setup codified as rules (`docs/setup-spec.md`), backtested on XAUUSD and then US30 at
> 4H/1H/5M, without ML in this phase. The rule-based backtester is implemented for XAUUSD
> through the in-sample report (`reports/xauusd_in_sample_2026-10-20.md`); the holdout is
> closed and US30 is not started.

The repository currently contains the verified quantitative foundation:

- reproducible Python configuration and dormant PostgreSQL migrations;
- normalized, validated daily OHLCV ingestion with replaceable market calendars, a
  closed-candle guard and versioned, never-overwritten local snapshots;
- causal (prefix-only) feature engineering with temporal leakage tests. Inputs are fixed,
  retrospectively adjusted snapshots, so this is not point-in-time provenance.
- reviewed offline backtesting and Decimal portfolio accounting (Phase 3), with
  next-observed-open execution and explicit research metric conventions.
- four versioned deterministic baselines and a complete audit-report CLI (Phase 4).
- research-only Logistic Regression, Random Forest and XGBoost, purged temporal folds,
  diagnostic reports and executable dataset-use restrictions (Phase 5).

Broker integration and live execution are not implemented. The configured broker mode is
`PAPER` and `trading_halted` defaults to true. These are reserved settings: no code path
trades yet, so nothing reads them.

## Quick start (Windows PowerShell)

```powershell
./scripts/bootstrap.ps1
Copy-Item .env.example .env
./scripts/check.ps1
```

`requirements-dev.lock` pins the exact environment verified on Windows/Python 3.12;
`pyproject.toml` remains the package's compatible dependency declaration.

PostgreSQL is dormant by owner decision: no application code reads or writes it, and research
uses the local file cache. To create the schema anyway, first create an empty local
database/user matching `.env` (the placeholder password is refused), then run:

```powershell
.venv/Scripts/alembic upgrade head
```

No tables need to be created manually.

## Historical data

Download the configured universe through the credential-free Yahoo chart adapter:

```powershell
.venv/Scripts/sia ingest --start 2018-01-01
```

Each run writes a new, never-overwritten snapshot under
`data/cache/daily/<provider>/snapshots/<retrieved_at>/` (manifest v2 with retrieval time, request
range and raw provider events). Existing caches, including the legacy v1 files, are never
replaced. The in-progress session is never cached: bars whose close has not passed on the selected
`--calendar` (`xnys` default; `crypto`, `fx`, `metals`) are dropped and logged.

Or ingest a user-supplied CSV without network access:

```powershell
.venv/Scripts/sia ingest-csv AAPL path/to/aapl.csv --adjustment-status adjusted
```

Required CSV columns are `date, open, high, low, close, volume` (case-insensitive).
Rows are normalized to UTC daily timestamps. Missing sessions are reported, not
fabricated; exact duplicate rows are removed and conflicting duplicates fail.

The Yahoo adapter applies its adjusted-close factor consistently to open, high, low, and
close and records the data as adjusted. Yahoo's corporate-action events are stored verbatim
in each v2 snapshot manifest (`provider_events`); they are recorded, not interpreted or
validated. Yahoo and Stooq are unofficial, zero-cost adapters without an
availability guarantee; neither is an architectural dependency. Stooq currently presents
a browser-verification challenge to programmatic requests and is retained only as an
optional adapter. Local CSV ingestion is the reproducible fallback.

## Repository map

```text
src/trading_agent/       Python package
  market_data/           validation, providers, cache, ingestion
  features/              causal (prefix-only) feature calculations
  backtest/              reviewed ledger, execution, metrics, baselines, reports
  governance.py          dataset tiers and fail-closed protected-use checks
  ml/                    research features/labels, folds, models, diagnostics, experiments
  db/                    SQLAlchemy metadata
  mentor/                rule-based mentor-setup backtester (in progress, see below)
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

Suite v2 (`--suite v2 --seeds 200`) adds single-asset hold, equal-weight and 10%-band v2
baselines, ranks every timing strategy inside a matched random-entry distribution, reports
round-trip metrics and the Deflated Sharpe Ratio, and appends to
`artifacts/experiments/log.jsonl`. See `docs/BASELINES_V2.md`.

See `docs/PHASE4_BASELINES.md` for signal rules, assumptions, audit format and the verified
full-universe comparison. Full reports stay local and refuse overwrite.

## Mentor setup backtester (in progress)

The rule-based backtester follows `docs/setup-spec.md`. Stage 2 (data) is implemented: a
fail-closed 5M CSV loader (UTC storage, WIB display, gap report against the market calendar)
and 1H/4H candles on the TradingView forex/metals grid (17:00 New York anchor). XAUUSD comes
from HistData.com M1 archives kept under the ignored `data/raw/histdata/`; the converter
validates them, converts the source clock to UTC and writes a 5M CSV with a provenance manifest:

```powershell
.venv/Scripts/sia mentor-histdata (Get-ChildItem data/raw/histdata/*.zip) --output data/xauusd_5m.csv
.venv/Scripts/sia mentor-load data/xauusd_5m.csv --source-timezone UTC
.venv/Scripts/sia mentor-verify-htf data/xauusd_5m.csv data/tradingview_4h.csv `
    --source-timezone UTC --reference-timezone Asia/Jakarta --tolerance 0.5
```

Stage 3 (detectors) is implemented. Export the detector chain per sweep (bias, context, shift,
CISD) for a visual check against the charts:

```powershell
.venv/Scripts/sia mentor-detect data/xauusd_5m.csv --source-timezone UTC `
    --slot-bounds data/xauusd_5m.uncertain.csv --output artifacts/mentor/detections.csv
```

Stages 4 and 5 (state machine and engine) are implemented. Run a predeclared grid (or the
defaults without `--grid`); the holdout is skipped unless the owner's approval text is given:

```powershell
.venv/Scripts/sia mentor-backtest data/xauusd_5m.csv --source-timezone UTC `
    --slot-bounds data/xauusd_5m.uncertain.csv --config configs/mentor/xauusd.toml --grid mandatory
```

Each run writes `artifacts/mentor/runs/<run id>/setups.csv` and `run.json` and is logged as a
trial in `artifacts/experiments/log.jsonl`.

Other CSV sources with timestamps such as `08.01.2024 00:00:00.000` need
`--timestamp-format "%d.%m.%Y %H:%M:%S.%f"`. Flat zero-volume bars inside calendar-closed
windows are dropped and counted; a bar that moves while the calendar says closed fails the load,
because it means the calendar assumptions do not match the source. The reference CSV holds
candle open times in the
chart's timezone with `timestamp, open, high, low, close`; the command exits with code 1 if any
candle is missing or differs by more than the tolerance.

## Research-only ML

The current cache is always `RESEARCH_ONLY`, including legacy manifests. It remains
useful development data, but cannot authorize production validation, model selection,
champion promotion, or RL/paper-production/live decisions. Merely assigning
`POINT_IN_TIME_CERTIFIED` is insufficient: the trusted verifier is intentionally unavailable
until PIT-1 provenance remediation. No production model is selected by these commands.

```powershell
.venv/Scripts/python -m trading_agent.cli dataset-eligibility --cache-dir data/cache/daily/yahoo_chart --use RESEARCH_TRAINING
.venv/Scripts/python -m trading_agent.cli ml-research --cache-dir data/cache/daily/yahoo_chart --output-dir artifacts/research/my-new-ml-run
```

Choose a new output directory for each run. `--use PRODUCTION_VALIDATION` fails closed.
Keep artifacts local; never load an untrusted joblib/pickle file. See
`docs/PHASE5_METHODOLOGY.md` for the fixed feature/label/split contract, contamination
flags, retention rules and PIT-1 gate, and `docs/PHASE5_RESULTS.md` for engineering evidence.

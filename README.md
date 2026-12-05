# Rule-Based Trading Research System

A local-first quantitative research and backtesting platform designed to test discretionary multi-timeframe price-action strategies systematically—without look-ahead bias or curve-fitting.

> **Core principle:** *Research never implies live deployment.* Every hypothesis is tested on historical data under strict cost assumptions and a sealed holdout set before any strategy is ever considered viable.

---

## Why It Exists

Discretionary trading setups are easy to rationalize in hindsight and hard to evaluate honestly. This project codifies a structured multi-timeframe setup (4H bias, 1H context, 5M execution) into deterministic software so every entry, stop, exit, and cancellation rule can be audited, reproduced, and measured after transaction costs.

---

## What It Does

- **Deterministic Strategy Engine** — Translates multi-timeframe market structure, liquidity sweeps, structure shifts, and order cancellation rules into reproducible state-machine logic.
- **Look-Ahead-Safe Backtesting** — Runs an event-driven backtester with causal swing detection, spread-cost modeling, and walk-forward parameter sweeps across 4+ years of XAUUSD data.
- **Honest Evaluation Discipline** — Pre-registers configurations, keeps the holdout period sealed, and records negative or inconclusive in-sample findings transparently instead of overfitting.
- **Automated Verification** — Strictly typed Python (mypy, uff) backed by 270+ pytest tests in CI, including leakage checks and deterministic replay tests.

---

## Tech Stack

- **Core:** Python 3.12, Pandas, NumPy, Pydantic, SQLAlchemy, Alembic, PostgreSQL
- **Validation & Tooling:** pytest, mypy, ruff, GitHub Actions CI

---

## Technical Documentation

For local setup (Windows PowerShell), CLI usage, historical data ingestion, and the repository map, see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

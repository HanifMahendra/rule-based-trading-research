# Agent Instructions

This file is the model-agnostic source of project rules for every AI coding agent. Model-specific
files (for example `CLAUDE.md`) import it and may only add tool-specific notes; they never relax it.

## Read before editing

1. `RULES.md` — safety and governance invariants.
2. `docs/VISION.md` — the owner's current direction (2026-10-18). It supersedes older assumptions.
3. `docs/PROJECT_STATE.md` — verified milestone, open risks and the next step.
4. `docs/DECISIONS.md` — architecture decision log (append-only).

Treat the repository as the authoritative project state. When documentation and code disagree,
the **code** defines actual behavior: report every discrepancy instead of silently choosing one.
Never invent facts. Mark anything the repository cannot establish as "unknown" and ask.

## Roles

- **Owner** — the human project owner. Only the owner approves plans, scope changes, new
  dependencies, paid services, pushes, model promotion and any use of real money.
- **Implementing agent** — any AI assistant editing this repository. It proposes, implements,
  tests and documents. It never approves its own work for promotion or deployment.
- **Reviewer** — an independent review role required at the checkpoints named in `RULES.md`,
  `docs/ROADMAP.md` and phase documents. An implementing agent's internal second pass is
  recorded as internal review, never as the independent reviewer's approval.

## Hard rules

- Never send orders to any exchange or broker, live or testnet.
- Never call paid APIs or add paid services without the owner's explicit approval and a cost estimate.
- Never `git push`, force-push or rewrite history without the owner's explicit permission.
- Never print the contents of secrets, keys or `.env` files. Report only their location.
- Never add credentials to the repository, weaken fail-closed behavior, or let a trained
  challenger deploy or promote itself.
- Never commit raw or cached market data, model binaries, logs or local environments.
- The system stays paper-only until the explicit live-trading gate in `RULES.md` is completed.
- Ask the owner before adding a timeframe, instrument, data source or dependency.
- Stop at every owner-defined checkpoint and wait for approval before continuing.

## Workflow

- Do not change code before the owner has approved the plan for that step.
- Work in small steps: tests first, minimal implementation, then update
  `docs/PROJECT_STATE.md` and `docs/DECISIONS.md`. Make one small local commit per step with a
  clear message.
- Published results are immutable. Never change the behavior behind a released version
  (for example `momentum-v1`). New behavior gets a new version, and equivalence tests protect
  the old one.
- Log every experiment (strategy, variant, parameters, data hash, outcome), including failures.
- Never present a result as edge unless it passes the edge gate in `RULES.md` rule 17: random-entry
  Sharpe percentile > 95 AND Deflated Sharpe Ratio ≥ 0.95, walk-forward out of sample on a target
  instrument. A high DSR without beating random entry is universe exposure or drift, not skill.
- Run `./scripts/check.ps1` (ruff, strict mypy, pytest with coverage) before every commit.

## Communication

Communicate with the owner in Indonesian. Technical terms and identifiers may stay in English.
Repository documentation and code comments are written in English unless the owner asks otherwise.

## Architecture (as implemented)

```text
src/trading_agent/
  market_data/   providers (Yahoo, Stooq), validation, calendars + closed-bar guard, cache,
                 aligned multi-symbol panels (panel.py)
  features/      causal close-bar technical features
  backtest/      Decimal ledger, next-open engine, metrics, baselines v1/v2, random entry,
                 round trips, Deflated Sharpe, comparison reports
  artifacts.py   deterministic never-overwritten JSON research artifacts
  ml/            research-only examples, purged folds, LR/RF/XGBoost, diagnostics
  governance.py  dataset tiers and the fail-closed data-use guard
  db/            dormant PostgreSQL schema (Alembic migrations)
```

The US-equity pipeline is frozen as an infrastructure regression testbed. Target instruments,
timeframes and models are defined in `docs/VISION.md`.

## Commands (Windows PowerShell)

```powershell
./scripts/bootstrap.ps1                 # create .venv from requirements-dev.lock
./scripts/check.ps1                     # ruff + mypy --strict + pytest --cov
./scripts/scan-secrets.ps1              # gitleaks over the full git history
.venv/Scripts/sia --help                # CLI entry point (trading_agent.cli:main)
```

## Code conventions

- Python 3.12, `src/` layout, strict mypy, ruff (line length 100).
- Frozen dataclasses and pure functions. Money uses `Decimal` in the ledger.
- Fail fast and fail closed with explicit errors. Never forward-fill or backfill market data.
- Every feature at bar `t` may use only bars that closed at or before `t`. Orders execute at
  the next executable event.
- Tests live under `tests/`, mirroring the package. Temporal changes need future-mutation tests.

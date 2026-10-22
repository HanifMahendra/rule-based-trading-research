# Agent Instructions

This file is the model-agnostic source of project rules for every AI coding agent. Model-specific
files (for example `CLAUDE.md`) import it and may only add tool-specific notes; they never relax it.
`CLAUDE.md` is local only: it is git-ignored and never published, so nothing an agent needs may
live only there.

## Current direction (2026-10-19)

- The core of the system is the owner's **trading mentor's setup, codified as rules**
  (TTrades/ICT): 4H bias, 1H context, 5M sweep (TS/TBS), shift, CISD, limit entry at the CISD
  level. ML comes later only as a filter (meta-labeling) and concept detector; a chart-image
  model is deferred until a numeric baseline exists.
- **Current phase: rule-based, event-driven backtester, no ML.** Stages, each shown to the owner
  before the next: spec → loader → detectors + tests → state machine → backtest engine → report.
- Instruments: XAUUSD first, then US30. Data: HistData.com M1 bid, converted to a UTC 5M CSV
  (`sia mentor-histdata`; clock = London time minus 5 h, spec R-D1b); 1H/4H are resampled
  from it. Volume is not available (always 0) and never a required feature.
- Honest statistics only: in R after costs, in-sample/holdout split, walk-forward, every variant
  counted, a random-entry baseline with identical exits. Nothing is called edge unless it passes
  `RULES.md` rule 17.
- Paper only; manual owner approval before any live trade is unchanged.
- Working mode (owner, 2026-10-19): decide **technical** questions (detector definitions,
  event order, parameter defaults, code design) yourself from the spec, `docs/mentor-notes.md`,
  the screenshots in `docs/mentor-examples/`, the data and research. Write the reason into the
  spec, mark it PROVISIONAL and list it in the spec's "Decisions for review". Validate decisions
  on data (do the detectors find patterns like the mentor's examples?).
- Ask the owner **only** for: (a) what only the mentor Yakitori can answer (phrase the question
  simply); (b) irreversible actions (pushes beyond what the owner allowed, rewriting remote
  history, deleting tracked files); (c) cost or broker numbers that affect conclusions.
- Stop and report at the end of each major stage (detectors, state machine, engine, report)
  with a short summary and the list of new PROVISIONAL decisions.
- No Claude/Claude Code attribution anywhere: commit messages, PR texts or tracked documents.
- Sections of older documents marked "Superseded by docs/decisions/001" are history. Do not
  delete them, or mentions of "Astra" (the owner's earlier ChatGPT model), without the owner's
  confirmation.

## Read before editing

1. `RULES.md` — safety and governance invariants.
2. `docs/decisions/` — numbered owner decisions. `001-pivot-to-rule-based-setup.md`
   (2026-10-19) sets the current direction: the mentor's rule-based setup, no ML in this phase.
3. `docs/setup-spec.md` — source of truth for the rule-based backtester code.
4. `docs/VISION.md` — the owner's direction of 2026-10-18, partly superseded by decision 001
   (sections marked "Superseded by docs/decisions/001").
5. `docs/PROJECT_STATE.md` — verified milestone, open risks and the next step.
6. `docs/DECISIONS.md` — architecture decision log (append-only).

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
  mentor/        rule-based mentor-setup backtester (docs/setup-spec.md): data/ (HistData
                 M1 converter, 5M loader, session mask, 1H/4H resampling), detectors/
                 (swings, liquidity, sweeps, shift, CISD, 4H bias, 1H context, ATR, export),
                 strategy/ (parameters, setup construction, order/position lifecycle),
                 backtest/ (engine with one position per instrument, holdout guard, runs,
                 grids, trial log), periods (frozen periods, walk-forward windows, holdout
                 pre-registration), review (seeded detector samples, charts, the
                 mentor's review template and the plain-chart recall week), evaluate
                 (precision, recall and CISD/Shift order from the mentor's filled forms),
                 instruments and price/fill rules
```

The US-equity pipeline is frozen as an infrastructure regression testbed. Target instruments,
timeframes and models are defined in `docs/decisions/001-pivot-to-rule-based-setup.md` and
`docs/setup-spec.md` (XAUUSD then US30; 4H/1H/5M; rule-based, no ML in this phase). The
rule-based backtester is implemented for XAUUSD through the in-sample report (stages 1 to 6,
`docs/PROJECT_STATE.md`); the holdout is closed and US30 is not started.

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

# Repository roadmap

Source: operator's project brief, superseded where it conflicts by `VISION.md` (2026-10-18).
A phase is accepted only after relevant tests, correctness review, reproducible configuration
and state/decision documentation. Commit locally in small verified steps. Push to the private
origin only with the owner's explicit permission. Stop at every owner-defined checkpoint, and
escalate credentials, material scope decisions, paid services and prescribed reviews.

Phases 6–17 below are the pre-2026-10-18 plan. The proposed replacement is in
`DESIGN_STEP8.md` section 8 (awaiting owner approval); it was drafted in the Step 8 design
document to match `VISION.md` (concept detectors, crypto/FX/gold instruments, drift-triggered
retraining, owner approval records).

> **Superseded by docs/decisions/001** (2026-10-19): the `DESIGN_STEP8.md` proposal is not
> adopted, and phases 6–17 below are no longer the plan. The current phase is a rule-based
> backtester for the mentor's setup (`docs/setup-spec.md`) on XAUUSD, then US30, built in the
> order spec → loader → detectors → state machine → backtest engine → report. A revised phase
> table will be drafted after that phase. The governance text at the end of this file still
> applies.

| Phase | Deliverable | Current status |
|---|---|---|
| 0 | Local Python/config/logging/tests, PostgreSQL/Alembic, repository docs/scripts | Implemented; native DB integration still unverified |
| 1 | Validated historical daily OHLCV, caching and provenance awareness | Implemented; as-of provenance limits documented |
| 2 | Causal technical features and temporal tests | Implemented on fixed input snapshots |
| 3 | Backtesting, portfolio accounting, fees/slippage and metrics | Verified synthetic research scope |
| 4 | Buy-and-hold, momentum, mean reversion, trend baselines | Verified synthetic research scope |
| 5 | Logistic Regression, Random Forest, XGBoost; purged walk-forward diagnostics | Verified RESEARCH_ONLY; 12 runs; no selection/promotion |
| PIT-1 | Equity as-of provenance and trusted certificate verification | Cancelled 2026-10-18 (equities are no longer a target); replaced by the Step 8 data-foundation design for the five target instruments |
| 6 | Rule regimes, then K-Means/GMM; train-only out-of-sample evaluation | Pending revision; blocked by the random-entry edge gate in `VISION.md` |
| 7 | Quantitative regime/strategy performance allocation updates | Not started |
| 8 | Small Gymnasium/SB3 RL policy with bounded allocation and risk-aware reward | Not started; environment/reward reviewer audit |
| 9 | Independent deterministic risk engine and three-way supervision gateway | Not started |
| 10 | Paper broker abstraction, idempotency, reconciliation and failure recovery | Not started; credentials and execution review |
| 11 | FastAPI control plane, secure single-operator login and persistent halt | Not started |
| 12 | Next.js dashboard, approvals, risk and model management, STOP TRADING | Not started |
| 13 | Evaluated champion/challenger lifecycle with human promotion | Not started; architecture review |
| 14 | Optional Ollama pretrained LLM outside the critical execution path | Not started |
| 15 | Free news/RAG context only after quantitative core validation | Not started |
| 16 | Extended paper operation, drift, failures, recovery and disconnect monitoring | Not started; elapsed operational evidence required |
| 17 | Pre-live audit of leakage, accounting, risk, execution, credentials, supervision | Not started; explicit reviewer audit and owner approval |

Self-improvement never authorizes self-deployment. Models cannot modify hard risk limits.
Live execution remains disabled; successful historical research alone cannot open the live
gate. Initial live trading, if separately approved after all gates, requires approval of
every trade. Paid dependencies and remote training require explicit cost authorization.

The operator's 2026-09-07 exception authorizes Phase 5 engineering on the existing
retrospectively adjusted cache. It does not certify historical availability or authorize
RL/paper-production/live decisions. The equity cache is retained unchanged as a frozen
infrastructure regression testbed. The central dataset-use guard has no production success
path until a trusted verifier is implemented and independently reviewed. Research model
scores and selection choices must not be reused as a frozen production evaluation protocol.

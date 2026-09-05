# Repository roadmap

Source: operator's project brief. A phase is accepted only after relevant tests, correctness
review, reproducible configuration and state/decision documentation. Commit and push verified
milestones to the existing private origin. Continue automatically unless credentials,
material scope decisions, paid services, or a prescribed safety review require escalation.

| Phase | Deliverable | Current status |
|---|---|---|
| 0 | Local Python/config/logging/tests, PostgreSQL/Alembic, repository docs/scripts | Implemented; native DB integration still unverified |
| 1 | Validated historical daily OHLCV, caching and provenance awareness | Implemented; as-of provenance limits documented |
| 2 | Causal technical features and temporal tests | Implemented on fixed input snapshots |
| 3 | Backtesting, portfolio accounting, fees/slippage and metrics | Verified synthetic research scope |
| 4 | Buy-and-hold, momentum, mean reversion, trend baselines | Verified synthetic research scope |
| 5 | Logistic Regression, Random Forest, XGBoost; purged walk-forward evaluation | Entry review and data-scope decision pending |
| 6 | Rule regimes, then K-Means/GMM; train-only out-of-sample evaluation | Not started |
| 7 | Quantitative regime/strategy performance allocation updates | Not started |
| 8 | Small Gymnasium/SB3 RL policy with bounded allocation and risk-aware reward | Not started; environment/reward Astra review |
| 9 | Independent deterministic risk engine and three-way supervision gateway | Not started |
| 10 | Paper broker abstraction, idempotency, reconciliation and failure recovery | Not started; credentials and execution review |
| 11 | FastAPI control plane, secure single-operator login and persistent halt | Not started |
| 12 | Next.js dashboard, approvals, risk and model management, STOP TRADING | Not started |
| 13 | Evaluated champion/challenger lifecycle with human promotion | Not started; architecture review |
| 14 | Optional Ollama pretrained LLM outside the critical execution path | Not started |
| 15 | Free news/RAG context only after quantitative core validation | Not started |
| 16 | Extended paper operation, drift, failures, recovery and disconnect monitoring | Not started; elapsed operational evidence required |
| 17 | Pre-live audit of leakage, accounting, risk, execution, credentials, supervision | Not started; explicit Astra review and human decision |

Self-improvement never authorizes self-deployment. Models cannot modify hard risk limits.
Live execution remains disabled; successful historical research alone cannot open the live
gate. Initial live trading, if separately approved after all gates, requires approval of
every trade. Paid dependencies and remote training require explicit cost authorization.

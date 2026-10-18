# Project Rules

1. Self-improvement never means self-deployment. Model promotion is a human action.
2. Deterministic risk controls are outside every ML, RL, and LLM component.
3. All safety-critical failures fail closed.
4. The default and only current broker mode is `PAPER`.
5. `STOP TRADING` persists a halt; liquidation is always a separate action.
6. The dashboard never holds broker secrets or communicates with a broker directly.
7. Training and execution are separate loops and separate production artifacts.
8. Market features and evaluation must be point-in-time correct. The operator-approved
   Phase 5 exception permits RESEARCH_ONLY engineering on retrospective data, never
   production-valid evaluation or a claim of historically available inputs.
9. Database state is migration-driven; credentials stay in the environment.
10. Prefer local, zero-cost infrastructure. Obtain approval before adding paid services.
11. Do not advance a phase while a known correctness defect remains.
12. Record architectural decisions and update `docs/PROJECT_STATE.md` at milestones.
13. Every production-validation, readiness, selection, promotion, or RL/paper-production/
    live decision workflow must call `governance.require_data_use` before side effects.
    Missing evidence or anything short of verified POINT_IN_TIME_CERTIFIED lineage fails
    closed. A metadata flag, high score, or research approval is not certification.
14. The data-foundation milestone defined by the Step 8 design (which replaces the cancelled
    equity PIT-1) and a working trusted certificate verifier are required before any
    production-valid ML evaluation. Research models remain research artifacts; human
    promotion and independent risk gates are still required after certification.
15. Retraining, drift-triggered or scheduled, only produces a CHALLENGER. It never replaces
    a live or paper model.
16. A model version may trade only with a recorded owner approval naming the model version,
    data hash, date and the comparison report against the champion. Before approval it must
    pass the edge gate and a paper-trading period. Real money then starts small.
17. Edge gate: on a target instrument, walk-forward and out of sample, the strategy's Sharpe
    ranks above the 95th percentile of its matched random-entry distribution AND its Deflated
    Sharpe Ratio is at least 0.95. Both are required; a high DSR alone reflects universe
    exposure or drift, not skill. No adaptive mechanism (Phase 6+) is built until at least one
    strategy passes this gate. Until then the focus is signal research.
18. Only closed candles may enter features. Live kline/tick handling must ignore bars that
    are not final.
19. The risk engine must compute aggregated USD exposure across all instruments.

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
14. PIT-1 provenance remediation and a working trusted certificate verifier are required
    before any production-valid ML evaluation. Research models remain research artifacts;
    human promotion and independent risk gates are still required after certification.

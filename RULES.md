# Project Rules

1. Self-improvement never means self-deployment. Model promotion is a human action.
2. Deterministic risk controls are outside every ML, RL, and LLM component.
3. All safety-critical failures fail closed.
4. The default and only current broker mode is `PAPER`.
5. `STOP TRADING` persists a halt; liquidation is always a separate action.
6. The dashboard never holds broker secrets or communicates with a broker directly.
7. Training and execution are separate loops and separate production artifacts.
8. Market features and evaluation must be point-in-time correct.
9. Database state is migration-driven; credentials stay in the environment.
10. Prefer local, zero-cost infrastructure. Obtain approval before adding paid services.
11. Do not advance a phase while a known correctness defect remains.
12. Record architectural decisions and update `docs/PROJECT_STATE.md` at milestones.

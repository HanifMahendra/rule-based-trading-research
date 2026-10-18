# Phase 5 research-only ML contract

Date: 2026-09-07. The operator approved research-only ML on existing adjusted caches.
The scope decision in PHASE5_ENTRY_REVIEW.md is resolved; no production authorization follows.

## Enforced eligibility

`DatasetTier` distinguishes RESEARCH_ONLY and POINT_IN_TIME_CERTIFIED. Legacy manifests
default to research; new caches declare research explicitly. A cache claiming certification
is rejected: this format has no evidence to support that claim. Cache reads now parse the
same bytes they hash, avoiding a second-read race. Existing files are retained unchanged; since
2026-10-18 (Step 2) cache writers also refuse to overwrite any file, so this is enforced by code.

Dataset evidence travels with examples, models, predictions and evaluation artifacts.
`require_data_use` blocks production validation, readiness, model selection, champion
promotion, edge claims, out-of-sample certification, and RL/paper-production/live decisions.
Missing/unknown evidence also fails. Merely supplying a certified enum cannot bypass the
guard: certificate verification has no success path pending provenance remediation.
Future operational workflows must call this central guard before any side effect; no
operational broker/promotion endpoint exists today. Python source edits or malicious local
code are outside this API trust boundary. Certification will remain necessary, not sufficient,
for human model promotion and deterministic risk/execution gates.

## Predeclared research design and contamination flags

- Prediction is DOWN=0, FLAT=1, UP=2 for close(t+5)/close(t)-1. Strictly below -1% is DOWN,
  strictly above +1% is UP; the inclusive band is FLAT. Unavailable tails remain unlabeled.
  Absolute return differences <= 1e-12 from either band edge are treated as the edge
  (relative tolerance zero), avoiding floating-point changes to inclusive labels.
- Each example carries a session label, information phase=CLOSE, and label_end session.
  These are logical times on a fixed snapshot, not a claim of actual historic known-at time.
- Feature selection is a fixed whitelist: 1/5/20-session returns, 5/20/50-SMA distances,
  RSI14, MACD/close, MACD-signal/close, MACD-histogram/close, ATR14/close, volatility20.
  No future-return, label, price-level, raw-volume or symbol-ID feature is used.
- Features reuse the causal Phase 2 engine. All-feature warm-up/invalid rows are dropped
  deterministically, without backfill, interpolation, or fitting on the full dataset.
- Calendar windows include ALL symbols on a session; no random row splitting. Default
  expanding folds train from 2018 through the year before each research test year 2021–2024.
  Training examples require label_end <= train_end. Test labels require label_end <= test_end.
  Rows crossing either boundary are purged and counted. The runner rejects overlapping or
  non-monotone fold tests and training cutoffs that overlap test dates.
- Label overlap within a fold and correlated symbols mean rows are not independent. No
  confidence intervals, statistical edge certification or independent-OOS claim is made.
- 2025 onward is excluded from default ML fitting/scoring. HOWEVER those dates were already
  inspected in Phase 4: they are not pristine project-level holdouts. A production protocol
  must reserve a new prospective/certified holdout and freeze selection before access.
- Each fold/model is newly fit. Logistic Regression uses train-fit StandardScaler in a
  Pipeline; trees use no fitted preprocessing. No tuning, early stopping on test data,
  feature selection, oversampling, calibration fitting, or model promotion is performed.
- Small fixed-seed Logistic Regression, Random Forest and XGBoost run on local CPU, one
  worker each. Training requires all three classes; missing classes fail the fold explicitly.
  Convergence failures are recorded as failures, never silently reported as successful fits.
- Report accuracy, macro-F1, log loss, multiclass Brier score (sum over classes, mean over
  examples), fixed-label confusion matrix, and reliability bins. A train-frequency dummy
  benchmark is scored on the same test rows. Metrics are research diagnostics, not trading
  profitability, probability calibration guarantees, or production model rankings.
- Store the predeclared configuration, dependency versions, split boundaries, sample hashes,
  feature/label versions, class counts, train-only scaler statistics, per-row predictions,
  failures and eligibility alongside fitted research models. Never auto-select a winner.
- Probabilities are separate from orders. No new ML-to-trading or RL control path is
  authorized by this phase. Paper-production is a protected use even though it uses no money.

Changing the neutral band, feature list, class handling, horizon, model settings or evaluation
years after viewing diagnostics is a new research experiment, not untouched validation.
Research configurations must not silently become the production evaluation protocol.

## Fixed estimator configuration and artifact handling

All estimators use seed 42 and one CPU thread. Remaining library defaults are bound by
the exact lockfile and implementation hash, not assumed portable across library versions.

| Estimator | Explicit settings |
|---|---|
| Logistic Regression | train-only StandardScaler; C=1; max_iter=2000 |
| Random Forest | 64 trees; max_depth=4; min_samples_leaf=5 |
| XGBoost | 64 trees; max_depth=4; learning_rate=0.05; multi:softprob; 3 classes; mlogloss; hist; subsample=1; colsample_bytree=1 |

`plan.json` is saved before fitting. Each run has model and prediction hashes, metadata,
and diagnostic metrics; `report.json` records the overall outcome. Any failed run means
nonzero CLI exit. Output directories cannot be reused or overwritten. Models store the
feature schema/version and label specification; inference rejects missing, duplicate,
unknown-time, naive-time and pre-training-cutoff identities before estimator access.
Only feature columns enter inference, even if future labels are present in a test table.

Joblib artifacts contain Python pickle data: load only files created locally by this
trusted pipeline. No public/untrusted deserializer or production loader is implemented.
Keep one accepted engineering run plus at most two investigation runs; do not remove the
existing market cache. Additional retention/deletion requires reviewing exact paths.
Artifacts, predictions, caches and virtual environments remain excluded from Git.

## Internal temporal and eligibility review

The predeclared contract above was inspected before fitting, followed by an explicit
implementation second pass. This is an internal engineering review, not an independent
external reviewer audit or a provenance certificate. Tests establish:

- all nine protected purposes fail before model fitting or artifact-directory creation;
- forged certification metadata and attempts to upgrade research wrappers fail;
- stored research artifacts retain promotion denial after a trusted-local round trip;
- future OHLCV perturbations preserve eligible training rows, and future feature changes
  preserve scaler statistics and coefficients; label/future-return changes cannot affect
  inference; repeated seeded fits reproduce probabilities;
- same-session panel splits, symbol-local labels, inclusive band edges, boundary purges,
  warm-up exclusions, missing classes, invalid probabilities and metric oracles behave as
  specified; prediction identities must carry known times (NaT cannot bypass the cutoff).

Production temporal validation still requires the independent PIT-1 audit below. The
research-only exception does not waive later RL, promotion, operational or pre-live reviews.

## Required provenance remediation milestone (PIT-1)

PIT-1 precedes ANY production-valid ML evaluation, readiness assessment or selection:

1. Capture immutable, content-addressed raw provider responses with provider, request,
   instrument identity, schema/parser version, retrieval time, source license and checksum.
   Do not infer missing historic retrieval times for current caches.
2. Preserve adjustment mode and dated corporate-action source evidence, including revisions,
   announcement/known-at, effective/ex-date and dividend payment times where available.
3. Distinguish event time from actual available/known-at time and ingestion time. A feature
   at decision time may only depend on inputs whose availability time is no later than it.
4. Define dataset versions with parent raw hashes, construction code/config hashes and a
   reproducible as-of join/build procedure. Late corrections must not rewrite old versions.
5. Account for historical universe membership, delistings, symbol changes and survivorship
   gaps. Document any provider coverage limitation; fail certification when requirements
   cannot be verified. Hashes alone prove identity, not historical truth or availability.
6. Independently audit as-of reconstruction, revisions, actions and temporal splits. Bind a
   trusted certification record to the exact dataset hash, coverage and protocol version.
   Add a verifier and negative tests BEFORE enabling any successful production eligibility.
7. Use a fresh prospective/certified holdout; research model choice/scores must not be
   laundered into production evidence. Human promotion and risk gates remain separate.

The current cache remains useful, read-only research input throughout this milestone.
PIT-1 does not promise that free providers can supply missing historic as-of evidence.

References: [scikit-learn leakage guidance](https://scikit-learn.org/stable/common_pitfalls.html)
supports train-only fitted preprocessing; [XGBoost API](https://xgboost.readthedocs.io/en/stable/python/python_api.html)
documents classifier objectives and deterministic seed/thread controls. The temporal label,
purge, provenance and eligibility rules above are this project's explicit contract.

# Phase 5 entry review: data-methodology decision

Date: 2026-09-06. Status: concrete review brief; training has not begun.

The prescribed next escalation is the leakage and walk-forward methodology audit. The
Phase 3 accounting review resolves engine causality but cannot certify data vintage.
Repository rule 8 and the roadmap's Phase 5/temporal-evaluation requirements apply.

## Evidence from the current implementation

1. YahooChartProvider constructs adjusted OHLC using the downloaded adjusted-close ratio.
   A new download may revise historical levels using later corporate actions.
2. Provider event data is placed in DataFrame attributes, but the CSV cache and its
   manifest do not serialize those attributes. There is no retained action ledger or
   retrieval/vintage history from which to reconstruct as-of training inputs.
3. FeatureEngine's SMA, MACD and ATR outputs contain absolute adjusted price levels;
   its temporal mutation test proves row causality on one fixed dataset, not provenance
   of the underlying historic observations.
4. The eight-symbol universe is chosen from currently liquid securities, with no dated
   historical membership or delisting coverage. This is selection/survivorship bias.
5. The reviewed backtest therefore deliberately sets production validation eligibility
   to false. A high model score cannot remove these limitations.

## Concrete paths for the operator's methodological decision

**Research-only ML:** Keep the existing dataset and explicitly scope Phase 5 to synthetic
experimentation. Preserve ineligibility for production validation on every training run,
model and report. Use scale-free features initially, retaining the limitation even when
ratios cancel later multiplicative adjustment factors. This does not satisfy a claim of
historically executable or provenance-verified model performance.

**Expand the data foundation first:** Add verifiable as-of price/action provenance and
historical universe coverage before calling Phase 5 evaluation point-in-time validated.
This is a material extension of Phase 1, not something the current adjusted cache can
recover. A data source and its coverage/licensing must be established without introducing
an unapproved recurring cost. No paid service has been selected or requested.

The choice matters because silently treating research-only scores as the required leakage-
audited acceptance evidence would weaken the roadmap; silently expanding Phase 1 would
exceed the request to preserve working components. Stop at this explicit scope decision.

## Proposed next evaluation contract, for review before training

- DOWN/FLAT/UP labels: fixed five-observed-session future close return with a predeclared
  neutral band. Each example carries feature time and label-end time. Classification
  probabilities remain distinct from trading actions and next-open portfolio returns.
- Whole-session calendar folds across all symbols; no random splitting of panel rows.
  Example train 2018–2020, test 2021; then expanding training to 2021, test 2022.
- Exclude training labels whose end exceeds the training cutoff. Do not discard purge
  semantics merely because feature timestamps are in the training window.
- Fit scaler, imputer, feature selection and any tuning only on training data. Tuning
  requires its own inner chronological/purged split, never the outer test period.
- Fixed-seed Logistic Regression, Random Forest and XGBoost; versioned hyperparameters,
  feature list, source hash, split boundaries, labels, metrics, and failed-run outcomes.
- Report classification and calibration separately from strategy PnL. Compare strategy
  behavior with the Phase 4 baselines on identical out-of-sample sessions and costs.
- Never tune the signal threshold, choose a champion or select features using test-fold
  results later presented as untouched holdout evaluation. Reserve a final holdout.
- Test future-price perturbations, cross-symbol dates, train-only preprocessing, label
  purge boundaries, missing classes, reproducibility and explicit ineligibility propagation.

No models, candidate promotions, new credentials, or external training jobs are created
until the scope above is settled and this methodology review is completed.

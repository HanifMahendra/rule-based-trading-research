# Phase 5 engineering verification — RESEARCH_ONLY

Verified 2026-09-07, Windows/Python 3.12.5. These are implementation diagnostics,
not a validated edge, certified out-of-sample result or production model selection.

## Reproducible run

```powershell
./scripts/check.ps1
.venv/Scripts/python -m pip check
.venv/Scripts/python -m trading_agent.cli ml-research --cache-dir data/cache/daily/yahoo_chart --output-dir artifacts/research/ml-phase5-2026-09-07-verified
```

The output above exists locally; reproductions must use a new output directory. The
earlier `ml-phase5-2026-09-07` run is retained as one investigation run before the final
prediction-identity hardening; neither run is a production candidate. No cache was replaced.

- Input: 17,448 rows, eight symbols, 2018-01-02 through 2026-09-04.
- 392 feature warm-up rows excluded; final unlabeled tails remain unavailable for scoring.
- All 12 runs succeeded. Each fold fits all three predeclared models independently.
- All 24 serialized model/prediction SHA256 checks passed. The verified folder contains
  38 files, 4,285,124 bytes (~4.1 MiB), excluded from source control.
- All existing cache data and manifest files match their pre-experiment byte hashes. (At the
  time this was procedural; since Step 2 on 2026-10-18 cache writers refuse to overwrite.)
- Models, predictions and reports remain RESEARCH_ONLY with production eligibility false.
- No selection, promotion, probability-to-order policy, paper-production or RL authorization.

| Research test year | Train through | Eligible training rows | Eligible test rows | Purged train / test |
|---|---|---:|---:|---:|
| 2021 | 2020-12-31 | 5,616 | 1,976 | 40 / 40 |
| 2022 | 2021-12-31 | 7,632 | 1,968 | 40 / 40 |
| 2023 | 2022-12-31 | 9,640 | 1,960 | 40 / 40 |
| 2024 | 2023-12-31 | 11,640 | 1,976 | 40 / 40 |

Each row applies to Logistic Regression, Random Forest and XGBoost. Reports preserve
accuracy, macro-F1, log loss, Brier score, confusion matrices, reliability bins and the
train-frequency benchmark without ranking models. No hyperparameters changed after
viewing the historical diagnostics. The final rerun only hardened input-identity checks.

## Audit identities

- Normalized input SHA256:
  `495d3f10d686b60a1407dbe8b1272c0f9a5e08ef6fa19f7df06b4a93cfcd54fd`
- Package source SHA256 at verified run:
  `83c33bf05c01ac8c153a19e3ee98716333cfe2f102baed3684054fb1d005aca8`
- Verified `report.json` SHA256:
  `ed4f15c49ba480b045eb18055c914030cf84b791e07deecce5ab495e7ab83dcf`
- The report retains all eight parent cache hashes, per-fold row hashes, model IDs,
  exact dependency versions and per-artifact hashes. Identity is not a provenance certificate.

## Acceptance checks

Ruff passed; strict mypy passed for 28 source files; 119 tests passed, measured coverage
91% overall and 100% for the central governance module and cache reader/writer. `pip check`
found no broken requirements. Real-cache CLI checks allowed RESEARCH_TRAINING and rejected
PRODUCTION_VALIDATION with DatasetUseDenied and nonzero exit.

The limitations and required PIT-1 milestone in `PHASE5_METHODOLOGY.md` remain binding.
In particular, previously inspected 2025+ dates cannot be presented as a pristine holdout.

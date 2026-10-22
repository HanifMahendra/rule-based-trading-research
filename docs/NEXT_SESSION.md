# Next session: start here

Entry point for a new session, which has no memory of earlier conversations. Written 2026-10-20.

## Read first, in this order

1. `AGENTS.md` (rules, working mode, current direction)
2. `docs/setup-spec.md` (source of truth for the code; sections 11 and 12 hold the open
   questions and the decisions for review)
3. `docs/mentor-notes.md` (the mentor Yakitori's answers and real examples)
4. `docs/NEXT_SESSION.md` (this file)
5. `reports/xauusd_in_sample_2026-10-20.md` (the in-sample report)

## Status

The rule-based backtester for the mentor's setup (XAUUSD, HistData.com M1 bid 2021-01 to
2026-10-16) is complete for the in-sample period: stage 1 spec, 2 data, 3 detectors, 4 state
machine, 5 engine, 6 report. **The result is negative.**

Main result (in sample 2021-01-01 to 2025-02-11 without February–July 2023; fixed default
configuration, no tuning; `cancel_a` on, `cancel_c` off, spread 0.30; R after costs):

| Configuration | Trades | Win rate | Expectancy R [95% CI] | Break-even win rate |
|---|---:|---:|---|---:|
| ANY, 1H context on | 360 | 14.7% | −0.234 [−0.380, −0.085] | 21.3% |
| ANY, 1H context off | 521 | 14.4% | −0.265 [−0.383, −0.144] | 22.0% |
| TBS_only, 1H context on | 269 | 12.3% | −0.374 [−0.526, −0.213] | 22.9% |
| TBS_only, 1H context off | 397 | 12.6% | −0.371 [−0.498, −0.236] | 23.2% |

Key findings:

- Every interval lies below zero.
- No better than random entry with the same geometry and exit rules (ANY with context at the
  53rd percentile of the bias-aligned baseline; TBS_only at the 5th to 13th, i.e. worse).
- The 4H bias adds nothing measurable: the bias-aligned and unfiltered random baselines are
  almost identical.
- Costs dominate: the median risk is about 2.0 price units, so the 0.30 spread costs about
  0.15R per trade (ANY with context: −0.154 at spread 0.20, −0.379 at 0.50).
- About 38% of the trades leave at break-even (a small loss of the cost).
- Walk-forward tuning adds no value (tuned −0.355 vs fixed −0.269 on the same test windows for
  ANY with context; no better for the others).
- The TS subset (+0.136 [−0.175, +0.465], 98 trades) is a post-hoc split among 369 trials with
  an interval spanning zero: not evidence.
- 369 mentor backtest runs are logged as trials (`artifacts/experiments/log.jsonl`, local).
- This is **not** an edge-gate evaluation (`RULES.md` rule 17).

## Holdout

- **Closed.** It has never been built or simulated (from 2025-02-12, `configs/mentor/xauusd.toml`).
- Pre-registration R-V8 applies: the holdout may only run the four configurations above with
  exactly their parameters (params ids `d6b2f7e9eb7f`, `cd8e10ef5830`, `9be589245a3a`,
  `0cf33d60a374`). The engine refuses anything else, even with an approval text.
- **Any rule or default change made after the in-sample numbers were seen is a new trial and
  needs a new owner pre-registration before it may touch the holdout.**

## Decisions waiting for the owner (nothing proceeds until the owner decides)

The owner postponed the next step on 2026-10-20: do not run the holdout and do not change any
rule.

- **a.** Run the holdout for the four pre-registered configurations as they are (a
  confirmation, but it uses up the holdout).
- **b.** Clarify the rules with Yakitori first (data snooping: every change is recorded as a
  new trial and pre-registered again).
- **c.** The real XAUUSD spread and commission of the owner's broker (0.30 is a placeholder;
  costs largely decide the result).

## Open questions for Yakitori (plain language)

The backtest uses the defaults in brackets until Yakitori answers.

1. **YQ-1** Can the candle that sweeps the low also be the Shift candle? *(Default: yes; 2.8% of
   the setups that reach a shift.)*
2. **YQ-2** After the sweep, if a later wick goes even lower but no candle closes below the sweep
   low, where does the SL go: under that lower wick, or under the original sweep low?
   *(Default: under the lowest wick; affects 19.7% of placed orders, median extra risk 17%.)*
3. **YQ-3** While the buy limit at the CISD waits, which "new bearish CISD" cancels it? Price
   coming back down to the CISD line almost always closes below the open of the latest small
   up-move first; if that already counts, most pullback entries are cancelled before they fill.
   *(Default: this cancellation is off; the strict reading is a comparison variant.)*
4. **YQ-4** What kind of "Break" moves the SL to break-even? In the US30 example the
   BE came after a break at a level far above the structure rule the backtest uses now (the
   first 5M close above the latest minor swing high after the fill). In the backtest about 38%
   of the trades leave at break-even.
5. **YQ-5** Must the CISD close come after the Shift, or may it come before or on the Shift
   candle? *(Default: order not required; before 34.7%, same candle 41.6%, after 23.6% of the
   in-sample sweeps that reached both.)*

## Useful commands (Windows PowerShell)

```powershell
./scripts/check.ps1
.venv/Scripts/sia mentor-load data/xauusd_5m.csv --source-timezone UTC
.venv/Scripts/sia mentor-report --help
.venv/Scripts/sia mentor-samples --help   # seeded in-sample detector samples for the mentor
.venv/Scripts/sia mentor-recall-week --help   # seeded plain-chart week for the mentor's recall
.venv/Scripts/sia mentor-evaluate --help      # precision, recall, CISD/Shift order from forms
```

Data (`data/`) and run artifacts (`artifacts/`) are local and not in git; the raw HistData
archives are under `data/raw/histdata/` with SHA256 hashes in its manifest.

# Baseline suite v2 and the random-entry null model

Step 3 of the 2026-10-18 plan (`VISION.md`). v1 baselines and the Phase 4 report are unchanged;
this suite adds new versions beside them. Everything here is asset-agnostic. It ran on the frozen
US-equity testbed only to validate infrastructure. It is **not** evidence about the target
instruments, and it is **not** the walk-forward out-of-sample edge gate in `RULES.md` rule 17.

## Strategies

| Label | Version string | Rule |
|---|---|---|
| buy_hold-v1 | unchanged v1 | Equal initial allocations at the first close, no rebalancing |
| spy_hold-v1 | `spy_hold-v1:a0.90` | One asset (`--hold-symbol`, default SPY) bought at the first close and held |
| equal_weight-v1 | `equal_weight-v1:a0.90:band0.10` | Equal sleeves across the panel, rebalanced only beyond the band |
| momentum/mean_reversion/trend-v1 | unchanged v1 | v1 signals, daily resizing |
| momentum/mean_reversion/trend-v2 | `<name>-v2:...:band0.10` | Identical v1 signal rules; resize only when `abs(target - held) / target > 10%`; entries and exits always trade |
| random_entry-v1 | `random_entry-v1:seed..:exposure..:hold..:warmup..:a..:band..` | Null model, below |

All use 90% of equity split across the panel, close-time quantities truncated to eight digits,
and next-observed-open fills, exactly as in v1. With a zero band, v2 reproduces v1 exactly (tested).

## Random-entry null model

Each symbol follows a two-state Markov chain after the warm-up. A flat symbol enters with
probability `e / ((1 - e) * h)` and an active one exits with probability `1 / h`. The stationary
time in the market is therefore `e`. If the entry probability would exceed 1, it is capped at 1
and exit becomes `(1 - e) / e`, which keeps the exposure while lengthening holds. Each symbol
uses its own PCG64 stream seeded by `(seed, SHA256(symbol))`. Results therefore do not depend
on universe order or worker count (tested serial vs parallel).

For each timing strategy, `e` is its realized post-warm-up exposure (share of symbol-sessions
held at the close), `h` its mean closed round-trip holding period in sessions, and the warm-up
and band are its own. Seeds 0–199 form the distribution. Percentiles are midranks; drawdown
is ranked so that a higher percentile means a *smaller* drawdown than the random runs. Hold
benchmarks have no entry timing to randomize and get no percentile.

## Round trips and Deflated Sharpe Ratio

A round trip runs from a symbol's position leaving zero until it returns to zero. Its PnL is
the sum of net disposal PnL within it, so rebalancing sales no longer count as separate wins.
The definition is sign-generic for future short support.

The Deflated Sharpe Ratio (Bailey and López de Prado, 2014) uses daily, non-annualized Sharpe
ratios, population skewness, non-excess kurtosis, and SR0 from the variance of the nine named
variants' Sharpe ratios (N = 9 trials). Earlier experiments on this data (Phase 4, Phase 5) are
not counted, so N understates the true number of trials. Both the DSR probability and
`SR - SR0` are reported. The edge gate (`RULES.md` rule 17) requires DSR ≥ 0.95 together with
a random-entry Sharpe percentile above 95, walk-forward out of sample on a target instrument.

## Verified run, 2026-10-18

```powershell
.venv/Scripts/python -m trading_agent.cli backtest --cache-dir data/cache/daily/yahoo_chart --output artifacts/research/baselines-v2-2026-10-18.json --price-mode synthetic_adjusted --suite v2 --seeds 200 --workers 15
```

Input panel SHA256 `495d3f10…54fd` (same as Phase 4): eight symbols, 2,181 sessions,
2018-01-02 to 2026-09-04, 100,000 initial cash, 1 bp commission, 5 bp slippage. Experiment
`20261018T142941Z-d41cd6580ce4`; report SHA256 `1df95656…9ee2` (116,914,002 bytes, ignored
`artifacts/`); nine experiment-log entries. Runtime 1,331 s on 15 worker processes (9 named
runs plus 1,200 random-entry runs).

| Strategy | Return | CAGR | Sharpe | DSR | Max DD | Fills | Round trips (win %) | Random-entry Sharpe p05/p50/p95 | Sharpe pct | Return pct | DD pct |
|---|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---:|
| buy_hold-v1 | 840.2% | 29.6% | 1.06 | 0.989 | 40.6% | 8 | 0 closed, 8 open | n/a | – | – | – |
| spy_hold-v1 | 203.7% | 13.7% | 0.82 | 0.938 | 31.1% | 1 | 0 closed, 1 open | n/a | – | – | – |
| equal_weight-v1 | 559.5% | 24.4% | 1.06 | 0.988 | 38.6% | 263 | 0 closed, 8 open | n/a | – | – | – |
| momentum-v1 | 140.1% | 10.7% | 0.83 | 0.944 | 25.6% | 11,556 | 790 (40.9%) | 0.69 / 0.88 / 1.07 | 33.5 | 9.0 | 64.5 |
| mean_reversion-v1 | 78.5% | 6.9% | 0.55 | 0.782 | 20.3% | 3,381 | 240 (73.3%) | 0.34 / 0.69 / 1.06 | 30.0 | 98.0 | 0.5 |
| trend-v1 | 181.9% | 12.7% | 0.93 | 0.970 | 26.2% | 11,219 | 180 (52.2%) | 0.77 / 0.97 / 1.15 | 36.5 | 14.5 | 58.5 |
| momentum-v2 | 143.7% | 10.8% | 0.84 | 0.945 | 25.6% | 1,699 | 790 (40.1%) | 0.69 / 0.88 / 1.06 | 37.0 | 12.5 | 66.0 |
| mean_reversion-v2 | 76.0% | 6.8% | 0.55 | 0.780 | 19.7% | 523 | 240 (73.3%) | 0.33 / 0.69 / 1.06 | 30.0 | 98.0 | 1.0 |
| trend-v2 | 182.7% | 12.8% | 0.94 | 0.970 | 26.0% | 498 | 180 (52.2%) | 0.77 / 0.97 / 1.15 | 38.5 | 15.5 | 65.5 |

SR0 (expected maximum daily Sharpe of nine unskilled trials) = 0.0181.

### Reading

- **No timing strategy beats its random-entry distribution.** Sharpe percentiles are 30–38.5,
  far below the 95th percentile. Random entry with the same exposure and holding period does
  as well or better on this survivor-selected bull-market panel.
- Mean reversion's 98th-percentile return comes with a drawdown worse than about 99% of
  random runs and a below-median Sharpe. This is concentration risk, not timing skill.
- The 10% band cuts fills by 85–96% (momentum 11,556 → 1,699; trend 11,219 → 498) at
  essentially unchanged return and risk. Round-trip counts are identical between v1 and v2, and win rates
  are nearly so (momentum 40.9% vs 40.1%). The v1 disposal win rate (for example 84% for momentum) was a rebalancing artifact;
  the round-trip win rate is 40.9%.
- High DSR probabilities (buy_hold 0.989, equal_weight 0.988, trend 0.970) without beating
  random entry indicate exposure to, or drift of, a survivor-selected bull-market universe, not
  skill. The trial count is also understated. No strategy passes the edge gate; the gate would
  also require walk-forward out-of-sample evaluation on a target instrument.
- Realized random-entry exposure matches its target (for example 0.621 vs 0.623 for momentum).
- Short-side tests are not possible yet; the ledger is long-only.

Retention: this report plus the Phase 4 report are the accepted research artifacts. No other
outputs from this step were kept.

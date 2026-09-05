# Phase 4 deterministic research baselines

All strategies use the Phase 3 causal callback and next-observed-open fills. Each gets the
same initial cash, input panel, fees and slippage. Defaults are deliberately untuned.

| Strategy | Signal | Holdings |
|---|---|---|
| buy_hold-v1 | First observed close only | Equal initial allocations, no subsequent rebalancing |
| momentum-v1 | Close exceeds close 20 observations ago | Long while positive, otherwise flat |
| mean_reversion-v1 | Close < 95% of trailing 20-close mean | Enter long; exit when close >= mean |
| trend-v1 | Trailing 20-close mean > trailing 50-close mean | Long while true, otherwise flat |

Warm-up observations never trade. Mean-reversion exit has hysteresis: held positions stay
active below the mean even if above the entry threshold. Each active sleeve targets 90%
of current equity divided by the full universe size; inactive sleeves stay cash. Apart
from buy-and-hold, sleeves rebalance daily using close-time quantities truncated to eight
fractional digits. Entry buffers reduce, but cannot guarantee against, gap rejection.
Buy-and-hold makes one attempt per symbol and does not retry a rejected opening order.
Subsequent rebalance attempts from other strategies receive new IDs. This is distinct from
replaying the same fill. No hard financial risk setting is changed by research allocation.

The gross two-way turnover convention counts all daily resizing; disposal-level win rate
is not a count of complete strategy round trips. Reports retain rejected and expired
orders and leave final holdings marked. There is no strategy or model promotion.

## Reproduce a comparison

```powershell
.venv/Scripts/python -m trading_agent.cli backtest --cache-dir data/cache/daily/yahoo_chart --output artifacts/research/comparison.json --price-mode synthetic_adjusted
```

Optional `--initial-cash`, `--commission-bps`, `--slippage-bps`, and `--fixed-fee` are recorded
in the audit. The input files must pass their cache checksums and form an aligned panel.
The report includes strategy parameters, input SHA256, orders, fills, disposal PnL and all
OPEN/CLOSE snapshots. Decimal money is serialized as text; undefined ratios as JSON null.
Existing output files are never overwritten. Research files stay under ignored `artifacts/`.
Retention: keep the latest accepted comparison and at most two deliberately selected
stress comparisons; review/delete older reports explicitly. No automatic data deletion.

## Verified run, 2026-09-06

Eight symbols, 17,448 bars, 2,181 observed sessions, 2018-01-02–2026-09-04.
Initial synthetic USD capital 100,000; commission 1 bp; slippage 5 bp; no fixed fee.

Normalized panel SHA256:
`495d3f10d686b60a1407dbe8b1272c0f9a5e08ef6fa19f7df06b4a93cfcd54fd`

| Baseline | Cumulative synthetic return | Close max drawdown | Fills | Rejections |
|---|---:|---:|---:|---:|
| Buy and hold | 840.16% | 40.58% | 8 | 0 |
| Momentum | 140.14% | 25.63% | 11,556 | 0 |
| Mean reversion | 78.47% | 20.31% | 3,381 | 0 |
| Trend | 181.94% | 26.25% | 11,219 | 0 |

Full local report: `artifacts/research/phase4-baselines-2026-09-06.json` (~64 MiB).
These descriptive results reflect survivor-selected, retrospectively adjusted research
data and modeling assumptions. They establish a reproducible comparison implementation,
not strategy selection evidence or deployable investment performance.

The baseline tests verify warm-ups, first-fill dates, mean-reversion exit, immutable
callbacks, repeatability, and future-mutation invariance. CLI tests verify checksummed
input, full JSON audit export, and refusal to overwrite an existing experiment.

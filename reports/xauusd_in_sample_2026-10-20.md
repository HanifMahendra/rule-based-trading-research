# XAUUSD mentor setup: in-sample report

Created 2026-10-19T19:13:06 UTC. Spec v0.8 (`docs/setup-spec.md`), data HistData.com XAUUSD M1 bid converted to 5M (`sia mentor-histdata`).

> **This is not an edge-gate evaluation (`RULES.md` rule 17).** Nothing in this report is evidence of an edge. The holdout is closed: it was neither built nor simulated.

## Scope

- In sample: 2021-01-01 to 2025-02-11, without 2023-02-01 to 2023-07-31 (excluded: missing session hours). Holdout from 2025-02-12: closed. Problem period from 2026-06-28: reported separately in section 5.
- Trials: **369 mentor backtest runs are logged in total** (368 distinct parameter sets); this report ran 368 distinct parameter sets (48 mandatory, 4 x 81 walk-forward combinations, overlaps run once).
- Holdout pre-registration (R-V8): only the four main configurations below, exactly (params ids `d6b2f7e9eb7f`, `cd8e10ef5830`, `9be589245a3a`, `0cf33d60a374`).
- Data and code: {'data\\xauusd_5m.csv': 'ae5558a677934ab1189a6af074d62ae3ce4e29dc1561a3015e4cbe8c35d40798'}; slot bounds {'data\\xauusd_5m.uncertain.csv': '64b946597aefb6342d78b2aa3e3e29c4f93396e0a411c2095bd8af0c8fbaa2f6'}; config {'configs\\mentor\\xauusd.toml': '5fb15c6e01ca9c6b240d8a97891cf231ea755b77fcb2ddee79c441f4d5ee25ba'}; code {'commit': 'c849465e0b52cafddaf496c63dd4dbd471de57b4', 'dirty': False}.
- Costs: spread 0.30 per trade (sensitivity 0.20 and 0.50 in section 3), commission 0, both placeholders (SQ-21). R multiples are after costs; 1R = entry minus stop at placement.
- Expectancy intervals: 95% percentile bootstrap over trades (10,000 resamples), which assumes independent trades.

## 1. Main result: fixed default configuration, no tuning

`cancel_a` on, `cancel_c` off, spread 0.30, every other parameter at its spec default.

| Configuration | Trades | Win rate | Expectancy R [95% CI] | Avg win R | Avg loss R | Profit factor | Max DD R | Break-even win rate | BE exits | Total R |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| ANY, 1H context on | 360 | 14.7% | -0.234 [-0.380, -0.085] | 2.80 | -0.76 | 0.64 | 104.0 | 21.3% | 137 | -84.2 |
| ANY, 1H context off | 521 | 14.4% | -0.265 [-0.383, -0.144] | 2.72 | -0.77 | 0.60 | 151.7 | 22.0% | 196 | -138.0 |
| TBS_only, 1H context on | 269 | 12.3% | -0.374 [-0.526, -0.213] | 2.71 | -0.81 | 0.47 | 112.1 | 22.9% | 96 | -100.6 |
| TBS_only, 1H context off | 397 | 12.6% | -0.371 [-0.498, -0.236] | 2.69 | -0.81 | 0.48 | 161.1 | 23.2% | 140 | -147.3 |

Orders and the one-position rule:

| Configuration | Orders simulated | Skipped while busy | Exited trades |
|---|---:|---:|---:|
| ANY, 1H context on | 543 | 30 | 360 |
| ANY, 1H context off | 696 | 40 | 521 |
| TBS_only, 1H context on | 409 | 17 | 269 |
| TBS_only, 1H context off | 534 | 24 | 397 |

`ANY` split by sweep type, and every main configuration split by side:

| Configuration | Split | Trades | Win rate | Expectancy R [95% CI] | Avg win R | Avg loss R | Profit factor | Max DD R | Break-even win rate | BE exits | Total R |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| ANY, 1H context on | TBS | 262 | 12.6% | -0.372 [-0.530, -0.201] | 2.71 | -0.82 | 0.48 | 109.0 | 23.1% | 91 | -97.5 |
| ANY, 1H context on | TS | 98 | 20.4% | +0.136 [-0.175, +0.465] | 2.95 | -0.58 | 1.29 | 13.1 | 16.6% | 46 | 13.3 |
| ANY, 1H context on | long | 178 | 13.5% | -0.330 [-0.529, -0.121] | 2.83 | -0.82 | 0.54 | 67.4 | 22.5% | 61 | -58.8 |
| ANY, 1H context on | short | 182 | 15.9% | -0.139 [-0.346, +0.078] | 2.78 | -0.69 | 0.76 | 42.8 | 19.9% | 76 | -25.3 |
| ANY, 1H context off | TBS | 386 | 12.7% | -0.369 [-0.497, -0.232] | 2.69 | -0.81 | 0.48 | 156.1 | 23.2% | 136 | -142.3 |
| ANY, 1H context off | TS | 135 | 19.3% | +0.032 [-0.213, +0.286] | 2.78 | -0.62 | 1.06 | 19.2 | 18.3% | 60 | 4.4 |
| ANY, 1H context off | long | 250 | 14.4% | -0.272 [-0.442, -0.093] | 2.83 | -0.79 | 0.60 | 70.0 | 21.9% | 90 | -67.9 |
| ANY, 1H context off | short | 271 | 14.4% | -0.258 [-0.414, -0.096] | 2.62 | -0.74 | 0.59 | 89.6 | 22.1% | 106 | -70.0 |
| TBS_only, 1H context on | long | 133 | 11.3% | -0.469 [-0.677, -0.244] | 2.73 | -0.88 | 0.40 | 64.3 | 24.3% | 42 | -62.4 |
| TBS_only, 1H context on | short | 136 | 13.2% | -0.281 [-0.494, -0.043] | 2.70 | -0.74 | 0.56 | 52.5 | 21.4% | 54 | -38.2 |
| TBS_only, 1H context off | long | 192 | 11.5% | -0.457 [-0.626, -0.270] | 2.65 | -0.86 | 0.40 | 89.7 | 24.5% | 62 | -87.8 |
| TBS_only, 1H context off | short | 205 | 13.7% | -0.290 [-0.469, -0.090] | 2.72 | -0.77 | 0.56 | 76.6 | 22.0% | 78 | -59.5 |

## 2. Random-entry baselines (identical exit rules)

For each real order, 200 seeds place a random order of the same side and geometry (entry offset from the close, stop, target and invalidation distances) at a random in-sample candle, simulated with the same lifecycle and costs. *Bias-aligned*: only candles where the 4H bias points in the order's direction. *No bias filter*: any candle, rule d switched off. The gap between the two isolates the 4H bias; the gap between the real setup and the bias-aligned baseline isolates the 5M trigger. Random orders are simulated independently.

| Configuration | Baseline | Real expectancy R | Baseline median [p5, p95] | Real percentile | Real R per order | Baseline R per order median [p5, p95] | Real percentile | Median exited random trades |
|---|---|---:|---|---:|---:|---|---:|---:|
| ANY, 1H context on | random entry, bias-aligned | -0.234 | -0.243 [-0.366, -0.090] | 53.0 | -0.155 | -0.143 [-0.223, -0.053] | 39.0 | 326 |
| ANY, 1H context on | random entry, no bias filter | -0.234 | -0.244 [-0.372, -0.102] | 54.5 | -0.155 | -0.146 [-0.228, -0.063] | 42.0 | 328 |
| ANY, 1H context off | random entry, bias-aligned | -0.265 | -0.228 [-0.328, -0.099] | 29.0 | -0.198 | -0.160 [-0.233, -0.070] | 19.5 | 487 |
| ANY, 1H context off | random entry, no bias filter | -0.265 | -0.228 [-0.340, -0.121] | 27.0 | -0.198 | -0.163 [-0.239, -0.082] | 18.5 | 490 |
| TBS_only, 1H context on | random entry, bias-aligned | -0.374 | -0.256 [-0.418, -0.080] | 12.5 | -0.246 | -0.153 [-0.255, -0.047] | 7.0 | 244 |
| TBS_only, 1H context on | random entry, no bias filter | -0.374 | -0.255 [-0.410, -0.094] | 12.0 | -0.246 | -0.155 [-0.245, -0.060] | 4.5 | 246 |
| TBS_only, 1H context off | random entry, bias-aligned | -0.371 | -0.227 [-0.378, -0.101] | 5.5 | -0.276 | -0.159 [-0.257, -0.069] | 3.5 | 370 |
| TBS_only, 1H context off | random entry, no bias filter | -0.371 | -0.240 [-0.370, -0.093] | 4.5 | -0.276 | -0.166 [-0.258, -0.063] | 2.5 | 373 |

## 3. Mandatory grid (descriptive, 48 runs)

Not a selection: the main result is fixed in advance. In sample.

| Sweep | 1H context | cancel a | cancel c | Spread | Orders | Trades | Expectancy R [95% CI] | Profit factor | Max DD R |
|---|---|---|---|---:|---:|---:|---|---:|---:|
| TBS_only | on | on | off | 0.20 | 448 | 299 | -0.275 [-0.423, -0.123] | 0.57 | 94.3 |
| TBS_only | on | on | off | 0.30 | 409 | 269 | -0.374 [-0.526, -0.213] | 0.47 | 112.1 |
| TBS_only | on | on | off | 0.50 | 329 | 213 | -0.554 [-0.726, -0.369] | 0.33 | 125.0 |
| TBS_only | on | on | any | 0.20 | 449 | 182 | -0.283 [-0.461, -0.097] | 0.56 | 56.4 |
| TBS_only | on | on | any | 0.30 | 409 | 157 | -0.405 [-0.588, -0.204] | 0.43 | 68.2 |
| TBS_only | on | on | any | 0.50 | 329 | 114 | -0.617 [-0.830, -0.382] | 0.27 | 71.1 |
| TBS_only | on | off | off | 0.20 | 442 | 337 | -0.306 [-0.441, -0.161] | 0.55 | 114.8 |
| TBS_only | on | off | off | 0.30 | 404 | 304 | -0.410 [-0.554, -0.258] | 0.45 | 134.7 |
| TBS_only | on | off | off | 0.50 | 327 | 239 | -0.602 [-0.762, -0.431] | 0.31 | 150.5 |
| TBS_only | on | off | any | 0.20 | 448 | 184 | -0.292 [-0.466, -0.102] | 0.54 | 58.7 |
| TBS_only | on | off | any | 0.30 | 408 | 159 | -0.415 [-0.601, -0.218] | 0.42 | 70.6 |
| TBS_only | on | off | any | 0.50 | 329 | 116 | -0.630 [-0.838, -0.397] | 0.26 | 73.8 |
| TBS_only | off | on | off | 0.20 | 600 | 441 | -0.295 [-0.413, -0.165] | 0.55 | 144.2 |
| TBS_only | off | on | off | 0.30 | 534 | 397 | -0.371 [-0.498, -0.236] | 0.48 | 161.1 |
| TBS_only | off | on | off | 0.50 | 420 | 314 | -0.530 [-0.676, -0.378] | 0.36 | 177.8 |
| TBS_only | off | on | any | 0.20 | 600 | 332 | -0.285 [-0.423, -0.141] | 0.56 | 103.0 |
| TBS_only | off | on | any | 0.30 | 534 | 295 | -0.349 [-0.494, -0.191] | 0.50 | 111.0 |
| TBS_only | off | on | any | 0.50 | 420 | 226 | -0.495 [-0.661, -0.317] | 0.38 | 118.0 |
| TBS_only | off | off | off | 0.20 | 596 | 493 | -0.313 [-0.428, -0.194] | 0.54 | 170.6 |
| TBS_only | off | off | off | 0.30 | 532 | 443 | -0.391 [-0.513, -0.265] | 0.47 | 188.9 |
| TBS_only | off | off | off | 0.50 | 418 | 344 | -0.557 [-0.697, -0.408] | 0.35 | 203.1 |
| TBS_only | off | off | any | 0.20 | 600 | 335 | -0.290 [-0.424, -0.144] | 0.55 | 105.3 |
| TBS_only | off | off | any | 0.30 | 534 | 298 | -0.354 [-0.497, -0.196] | 0.49 | 113.5 |
| TBS_only | off | off | any | 0.50 | 420 | 227 | -0.500 [-0.666, -0.317] | 0.38 | 119.5 |
| ANY | on | on | off | 0.20 | 596 | 398 | -0.154 [-0.292, -0.013] | 0.74 | 84.1 |
| ANY | on | on | off | 0.30 | 543 | 360 | -0.234 [-0.380, -0.085] | 0.64 | 104.0 |
| ANY | on | on | off | 0.50 | 443 | 292 | -0.379 [-0.539, -0.204] | 0.50 | 125.9 |
| ANY | on | on | any | 0.20 | 600 | 245 | -0.182 [-0.343, -0.008] | 0.69 | 52.0 |
| ANY | on | on | any | 0.30 | 546 | 214 | -0.273 [-0.440, -0.091] | 0.57 | 63.7 |
| ANY | on | on | any | 0.50 | 446 | 162 | -0.445 [-0.642, -0.232] | 0.41 | 72.4 |
| ANY | on | off | off | 0.20 | 585 | 441 | -0.209 [-0.336, -0.080] | 0.67 | 113.2 |
| ANY | on | off | off | 0.30 | 533 | 398 | -0.290 [-0.426, -0.150] | 0.58 | 134.8 |
| ANY | on | off | off | 0.50 | 439 | 321 | -0.442 [-0.597, -0.283] | 0.45 | 155.8 |
| ANY | on | off | any | 0.20 | 599 | 247 | -0.190 [-0.351, -0.019] | 0.68 | 54.3 |
| ANY | on | off | any | 0.30 | 545 | 216 | -0.281 [-0.450, -0.105] | 0.56 | 66.1 |
| ANY | on | off | any | 0.50 | 446 | 164 | -0.455 [-0.650, -0.243] | 0.40 | 75.1 |
| ANY | off | on | off | 0.20 | 787 | 581 | -0.191 [-0.301, -0.077] | 0.68 | 127.9 |
| ANY | off | on | off | 0.30 | 696 | 521 | -0.265 [-0.383, -0.144] | 0.60 | 151.7 |
| ANY | off | on | off | 0.50 | 560 | 423 | -0.409 [-0.542, -0.273] | 0.47 | 184.5 |
| ANY | off | on | any | 0.20 | 790 | 441 | -0.198 [-0.320, -0.073] | 0.66 | 95.7 |
| ANY | off | on | any | 0.30 | 698 | 391 | -0.267 [-0.394, -0.130] | 0.58 | 112.4 |
| ANY | off | on | any | 0.50 | 562 | 308 | -0.410 [-0.554, -0.256] | 0.45 | 132.2 |
| ANY | off | off | off | 0.20 | 781 | 642 | -0.215 [-0.319, -0.107] | 0.66 | 154.4 |
| ANY | off | off | off | 0.30 | 693 | 574 | -0.290 [-0.401, -0.173] | 0.58 | 182.3 |
| ANY | off | off | off | 0.50 | 557 | 456 | -0.437 [-0.565, -0.305] | 0.45 | 210.6 |
| ANY | off | off | any | 0.20 | 790 | 447 | -0.206 [-0.323, -0.080] | 0.65 | 100.3 |
| ANY | off | off | any | 0.30 | 698 | 396 | -0.276 [-0.403, -0.139] | 0.57 | 117.2 |
| ANY | off | off | any | 0.50 | 562 | 311 | -0.418 [-0.559, -0.271] | 0.44 | 136.1 |

## 4. Walk-forward (secondary): does tuning add value?

15 windows inside the two clean in-sample blocks (6-month train, 2-month test, 2-month step). On each training window the combination of `timeout_n`, `shift_timeout`, `context_valid_h` and `min_rr` (81 combinations) with the highest expectancy among those with at least 20 trades is chosen and scored on the next test window. *Fixed* is the main configuration on exactly the same test windows.

| Configuration | Variant | Trades | Win rate | Expectancy R [95% CI] | Avg win R | Avg loss R | Profit factor | Max DD R | Break-even win rate | BE exits | Total R | Windows without a choice |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ANY, 1H context on | tuned | 184 | 10.9% | -0.355 [-0.542, -0.157] | 3.01 | -0.76 | 0.48 | 70.4 | 20.3% | 70 | -65.3 | 0 |
| ANY, 1H context on | fixed | 260 | 14.2% | -0.269 [-0.433, -0.103] | 2.68 | -0.76 | 0.59 | 84.3 | 22.0% | 96 | -70.0 | - |
| ANY, 1H context off | tuned | 286 | 10.5% | -0.366 [-0.512, -0.211] | 2.97 | -0.76 | 0.46 | 108.5 | 20.3% | 114 | -104.8 | 0 |
| ANY, 1H context off | fixed | 373 | 12.9% | -0.309 [-0.437, -0.177] | 2.65 | -0.75 | 0.52 | 120.5 | 22.0% | 147 | -115.2 | - |
| TBS_only, 1H context on | tuned | 180 | 11.7% | -0.426 [-0.597, -0.236] | 2.62 | -0.83 | 0.42 | 82.6 | 24.0% | 59 | -76.7 | 0 |
| TBS_only, 1H context on | fixed | 191 | 11.5% | -0.427 [-0.590, -0.242] | 2.59 | -0.82 | 0.41 | 84.1 | 24.0% | 64 | -81.5 | - |
| TBS_only, 1H context off | tuned | 250 | 9.2% | -0.470 [-0.617, -0.316] | 2.82 | -0.80 | 0.36 | 117.9 | 22.2% | 92 | -117.4 | 0 |
| TBS_only, 1H context off | fixed | 288 | 10.4% | -0.453 [-0.585, -0.306] | 2.62 | -0.81 | 0.38 | 132.4 | 23.6% | 104 | -130.4 | - |

Chosen combinations per window:

| Configuration | Test window | Chosen (timeout_n / shift_timeout / context_valid_h / min_rr) | Train trades | Train expectancy R | Test trades |
|---|---|---|---:|---:|---:|
| ANY, 1H context on | 2021-07-01 to 2021-09-01 | 96 / 24 / 1 / 3.0 | 22 | 0.154 | 3 |
| ANY, 1H context on | 2021-09-01 to 2021-11-01 | 24 / 24 / 2 / 2.0 | 28 | -0.496 | 10 |
| ANY, 1H context on | 2021-11-01 to 2022-01-01 | 24 / 24 / 1 / 1.5 | 41 | -0.386 | 14 |
| ANY, 1H context on | 2022-01-01 to 2022-03-01 | 24 / 24 / 1 / 1.5 | 41 | -0.399 | 8 |
| ANY, 1H context on | 2022-03-01 to 2022-05-01 | 24 / 24 / 1 / 1.5 | 36 | -0.427 | 13 |
| ANY, 1H context on | 2022-05-01 to 2022-07-01 | 24 / 24 / 1 / 1.5 | 35 | -0.145 | 22 |
| ANY, 1H context on | 2022-07-01 to 2022-09-01 | 24 / 24 / 1 / 1.5 | 43 | -0.051 | 21 |
| ANY, 1H context on | 2022-09-01 to 2022-11-01 | 96 / 24 / 1 / 3.0 | 20 | 0.022 | 7 |
| ANY, 1H context on | 2022-11-01 to 2023-01-01 | 24 / 24 / 1 / 1.5 | 61 | -0.305 | 15 |
| ANY, 1H context on | 2024-02-01 to 2024-04-01 | 48 / 24 / 1 / 2.0 | 26 | 0.081 | 12 |
| ANY, 1H context on | 2024-04-01 to 2024-06-01 | 48 / 24 / 1 / 1.5 | 41 | 0.078 | 14 |
| ANY, 1H context on | 2024-06-01 to 2024-08-01 | 48 / 24 / 2 / 1.5 | 41 | -0.250 | 15 |
| ANY, 1H context on | 2024-08-01 to 2024-10-01 | 48 / 24 / 1 / 3.0 | 20 | -0.237 | 2 |
| ANY, 1H context on | 2024-10-01 to 2024-12-01 | 48 / 24 / 2 / 1.5 | 52 | -0.328 | 20 |
| ANY, 1H context on | 2024-12-01 to 2025-02-01 | 96 / 24 / 1 / 3.0 | 20 | -0.135 | 8 |
| ANY, 1H context off | 2021-07-01 to 2021-09-01 | 96 / 24 / 1 / 3.0 | 29 | -0.147 | 6 |
| ANY, 1H context off | 2021-09-01 to 2021-11-01 | 24 / 24 / 1 / 1.5 | 72 | -0.477 | 19 |
| ANY, 1H context off | 2021-11-01 to 2022-01-01 | 24 / 36 / 1 / 1.5 | 61 | -0.321 | 26 |
| ANY, 1H context off | 2022-01-01 to 2022-03-01 | 24 / 48 / 1 / 1.5 | 66 | -0.197 | 16 |
| ANY, 1H context off | 2022-03-01 to 2022-05-01 | 24 / 48 / 1 / 1.5 | 63 | -0.277 | 20 |
| ANY, 1H context off | 2022-05-01 to 2022-07-01 | 24 / 48 / 1 / 1.5 | 63 | -0.173 | 23 |
| ANY, 1H context off | 2022-07-01 to 2022-09-01 | 24 / 24 / 1 / 2.0 | 39 | -0.293 | 26 |
| ANY, 1H context off | 2022-09-01 to 2022-11-01 | 24 / 24 / 1 / 2.0 | 55 | -0.336 | 17 |
| ANY, 1H context off | 2022-11-01 to 2023-01-01 | 24 / 36 / 1 / 1.5 | 82 | -0.456 | 29 |
| ANY, 1H context off | 2024-02-01 to 2024-04-01 | 24 / 24 / 1 / 1.5 | 60 | 0.010 | 17 |
| ANY, 1H context off | 2024-04-01 to 2024-06-01 | 24 / 24 / 1 / 1.5 | 51 | -0.020 | 21 |
| ANY, 1H context off | 2024-06-01 to 2024-08-01 | 48 / 24 / 1 / 1.5 | 60 | -0.211 | 26 |
| ANY, 1H context off | 2024-08-01 to 2024-10-01 | 24 / 24 / 1 / 3.0 | 22 | -0.116 | 3 |
| ANY, 1H context off | 2024-10-01 to 2024-12-01 | 96 / 24 / 1 / 1.5 | 76 | -0.331 | 30 |
| ANY, 1H context off | 2024-12-01 to 2025-02-01 | 24 / 24 / 1 / 3.0 | 22 | 0.063 | 7 |
| TBS_only, 1H context on | 2021-07-01 to 2021-09-01 | 24 / 24 / 1 / 1.5 | 37 | -0.070 | 13 |
| TBS_only, 1H context on | 2021-09-01 to 2021-11-01 | 24 / 24 / 2 / 1.5 | 42 | -0.453 | 10 |
| TBS_only, 1H context on | 2021-11-01 to 2022-01-01 | 24 / 24 / 1 / 1.5 | 34 | -0.293 | 11 |
| TBS_only, 1H context on | 2022-01-01 to 2022-03-01 | 24 / 24 / 1 / 1.5 | 34 | -0.451 | 7 |
| TBS_only, 1H context on | 2022-03-01 to 2022-05-01 | 24 / 24 / 1 / 1.5 | 28 | -0.504 | 9 |
| TBS_only, 1H context on | 2022-05-01 to 2022-07-01 | 48 / 24 / 2 / 1.5 | 29 | -0.451 | 18 |
| TBS_only, 1H context on | 2022-07-01 to 2022-09-01 | 48 / 24 / 2 / 1.5 | 36 | -0.379 | 14 |
| TBS_only, 1H context on | 2022-09-01 to 2022-11-01 | 24 / 24 / 1 / 1.5 | 39 | -0.302 | 13 |
| TBS_only, 1H context on | 2022-11-01 to 2023-01-01 | 24 / 24 / 1 / 1.5 | 43 | -0.411 | 9 |
| TBS_only, 1H context on | 2024-02-01 to 2024-04-01 | 48 / 24 / 2 / 1.5 | 29 | -0.349 | 15 |
| TBS_only, 1H context on | 2024-04-01 to 2024-06-01 | 48 / 24 / 1 / 1.5 | 30 | -0.237 | 9 |
| TBS_only, 1H context on | 2024-06-01 to 2024-08-01 | 48 / 24 / 2 / 1.5 | 30 | -0.337 | 9 |
| TBS_only, 1H context on | 2024-08-01 to 2024-10-01 | 48 / 24 / 2 / 1.5 | 34 | -0.299 | 15 |
| TBS_only, 1H context on | 2024-10-01 to 2024-12-01 | 48 / 24 / 2 / 1.5 | 34 | -0.601 | 18 |
| TBS_only, 1H context on | 2024-12-01 to 2025-02-01 | 24 / 24 / 1 / 2.0 | 31 | -0.417 | 10 |
| TBS_only, 1H context off | 2021-07-01 to 2021-09-01 | 48 / 24 / 1 / 3.0 | 21 | -0.153 | 6 |
| TBS_only, 1H context off | 2021-09-01 to 2021-11-01 | 24 / 24 / 1 / 1.5 | 58 | -0.434 | 14 |
| TBS_only, 1H context off | 2021-11-01 to 2022-01-01 | 24 / 24 / 1 / 1.5 | 49 | -0.393 | 21 |
| TBS_only, 1H context off | 2022-01-01 to 2022-03-01 | 24 / 48 / 1 / 1.5 | 55 | -0.294 | 15 |
| TBS_only, 1H context off | 2022-03-01 to 2022-05-01 | 24 / 48 / 1 / 1.5 | 51 | -0.402 | 15 |
| TBS_only, 1H context off | 2022-05-01 to 2022-07-01 | 24 / 48 / 1 / 1.5 | 52 | -0.318 | 15 |
| TBS_only, 1H context off | 2022-07-01 to 2022-09-01 | 24 / 24 / 1 / 2.0 | 29 | -0.388 | 18 |
| TBS_only, 1H context off | 2022-09-01 to 2022-11-01 | 24 / 24 / 1 / 2.0 | 37 | -0.369 | 14 |
| TBS_only, 1H context off | 2022-11-01 to 2023-01-01 | 24 / 36 / 1 / 1.5 | 59 | -0.493 | 20 |
| TBS_only, 1H context off | 2024-02-01 to 2024-04-01 | 24 / 24 / 1 / 1.5 | 44 | -0.013 | 16 |
| TBS_only, 1H context off | 2024-04-01 to 2024-06-01 | 48 / 24 / 1 / 1.5 | 40 | -0.108 | 16 |
| TBS_only, 1H context off | 2024-06-01 to 2024-08-01 | 48 / 24 / 1 / 1.5 | 46 | -0.243 | 18 |
| TBS_only, 1H context off | 2024-08-01 to 2024-10-01 | 48 / 24 / 1 / 1.5 | 51 | -0.507 | 20 |
| TBS_only, 1H context off | 2024-10-01 to 2024-12-01 | 96 / 24 / 1 / 1.5 | 54 | -0.579 | 24 |
| TBS_only, 1H context off | 2024-12-01 to 2025-02-01 | 96 / 24 / 1 / 2.0 | 46 | -0.388 | 18 |

## 5. Periods reported separately (not pooled)

| Configuration | Period | Trades | Win rate | Expectancy R [95% CI] | Avg win R | Avg loss R | Profit factor | Max DD R | Break-even win rate | BE exits | Total R |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| ANY, 1H context on | excluded 2023-02 to 2023-07 | 5 | 20.0% | +0.164 [-1.272, +2.563] | 4.74 | -0.98 | 1.21 | 2.6 | 17.1% | 1 | 0.8 |
| ANY, 1H context on | problem period | 25 | 12.0% | -0.127 [-0.711, +0.620] | 3.92 | -0.68 | 0.79 | 11.7 | 14.8% | 10 | -3.2 |
| ANY, 1H context off | excluded 2023-02 to 2023-07 | 8 | 12.5% | -0.421 [-1.227, +0.716] | 3.26 | -0.95 | 0.49 | 6.5 | 22.5% | 2 | -3.4 |
| ANY, 1H context off | problem period | 46 | 10.9% | -0.041 [-0.540, +0.572] | 4.89 | -0.64 | 0.93 | 13.2 | 11.6% | 20 | -1.9 |
| TBS_only, 1H context on | excluded 2023-02 to 2023-07 | 5 | 20.0% | +0.164 [-1.272, +2.563] | 4.74 | -0.98 | 1.21 | 2.6 | 17.1% | 1 | 0.8 |
| TBS_only, 1H context on | problem period | 22 | 13.6% | -0.094 [-0.777, +0.749] | 3.92 | -0.73 | 0.85 | 10.6 | 15.6% | 8 | -2.1 |
| TBS_only, 1H context off | excluded 2023-02 to 2023-07 | 7 | 14.3% | -0.471 [-1.321, +0.831] | 3.26 | -1.09 | 0.50 | 6.4 | 25.1% | 1 | -3.3 |
| TBS_only, 1H context off | problem period | 38 | 10.5% | +0.018 [-0.556, +0.698] | 5.35 | -0.61 | 1.03 | 10.6 | 10.2% | 17 | 0.7 |

## 6. Setup funnel (in sample)

| Configuration | Outcome | Setups |
|---|---|---:|
| ANY, 1H context on | `rejected:bias_not_aligned` | 7105 |
| ANY, 1H context on | `rejected:shift_invalidated` | 3730 |
| ANY, 1H context on | `rejected:rr_below_min` | 958 |
| ANY, 1H context on | `rejected:no_context` | 882 |
| ANY, 1H context on | `rejected:cisd_timeout` | 333 |
| ANY, 1H context on | `filled:SL` | 170 |
| ANY, 1H context on | `cancelled:a_tp_touched` | 148 |
| ANY, 1H context on | `filled:BE` | 137 |
| ANY, 1H context on | `filled:TP` | 53 |
| ANY, 1H context on | `rejected:no_target` | 51 |
| ANY, 1H context on | `rejected:invalidated` | 45 |
| ANY, 1H context on | `cancelled:e_timeout` | 31 |
| ANY, 1H context on | `skipped_busy:skipped_busy` | 30 |
| ANY, 1H context on | `rejected:context_expired` | 26 |
| ANY, 1H context on | `rejected:bias_changed` | 20 |
| ANY, 1H context on | `rejected:shift_timeout` | 7 |
| ANY, 1H context on | `rejected:shift_segment_end` | 5 |
| ANY, 1H context on | `cancelled:d_bias_reversed` | 3 |
| ANY, 1H context on | `cancelled:data_hole` | 1 |
| ANY, 1H context off | `rejected:bias_not_aligned` | 7105 |
| ANY, 1H context off | `rejected:shift_invalidated` | 3730 |
| ANY, 1H context off | `rejected:rr_below_min` | 1661 |
| ANY, 1H context off | `rejected:cisd_timeout` | 333 |
| ANY, 1H context off | `filled:SL` | 250 |
| ANY, 1H context off | `filled:BE` | 196 |
| ANY, 1H context off | `cancelled:a_tp_touched` | 142 |
| ANY, 1H context off | `filled:TP` | 75 |
| ANY, 1H context off | `rejected:invalidated` | 75 |
| ANY, 1H context off | `rejected:no_target` | 49 |
| ANY, 1H context off | `skipped_busy:skipped_busy` | 40 |
| ANY, 1H context off | `rejected:bias_changed` | 34 |
| ANY, 1H context off | `cancelled:e_timeout` | 21 |
| ANY, 1H context off | `cancelled:d_bias_reversed` | 10 |
| ANY, 1H context off | `rejected:shift_timeout` | 7 |
| ANY, 1H context off | `rejected:shift_segment_end` | 5 |
| ANY, 1H context off | `cancelled:data_hole` | 2 |
| TBS_only, 1H context on | `rejected:bias_not_aligned` | 5349 |
| TBS_only, 1H context on | `rejected:shift_invalidated` | 2994 |
| TBS_only, 1H context on | `rejected:rr_below_min` | 686 |
| TBS_only, 1H context on | `rejected:no_context` | 589 |
| TBS_only, 1H context on | `rejected:cisd_timeout` | 216 |
| TBS_only, 1H context on | `filled:SL` | 140 |
| TBS_only, 1H context on | `cancelled:a_tp_touched` | 114 |
| TBS_only, 1H context on | `filled:BE` | 96 |
| TBS_only, 1H context on | `rejected:no_target` | 40 |
| TBS_only, 1H context on | `rejected:invalidated` | 37 |
| TBS_only, 1H context on | `filled:TP` | 33 |
| TBS_only, 1H context on | `cancelled:e_timeout` | 23 |
| TBS_only, 1H context on | `skipped_busy:skipped_busy` | 17 |
| TBS_only, 1H context on | `rejected:context_expired` | 16 |
| TBS_only, 1H context on | `rejected:bias_changed` | 15 |
| TBS_only, 1H context on | `rejected:shift_timeout` | 5 |
| TBS_only, 1H context on | `rejected:shift_segment_end` | 3 |
| TBS_only, 1H context on | `cancelled:d_bias_reversed` | 2 |
| TBS_only, 1H context on | `cancelled:data_hole` | 1 |
| TBS_only, 1H context off | `rejected:bias_not_aligned` | 5349 |
| TBS_only, 1H context off | `rejected:shift_invalidated` | 2994 |
| TBS_only, 1H context off | `rejected:rr_below_min` | 1137 |
| TBS_only, 1H context off | `rejected:cisd_timeout` | 216 |
| TBS_only, 1H context off | `filled:SL` | 207 |
| TBS_only, 1H context off | `filled:BE` | 140 |
| TBS_only, 1H context off | `cancelled:a_tp_touched` | 115 |
| TBS_only, 1H context off | `rejected:invalidated` | 51 |
| TBS_only, 1H context off | `filled:TP` | 50 |
| TBS_only, 1H context off | `rejected:no_target` | 35 |
| TBS_only, 1H context off | `rejected:bias_changed` | 28 |
| TBS_only, 1H context off | `skipped_busy:skipped_busy` | 24 |
| TBS_only, 1H context off | `cancelled:e_timeout` | 13 |
| TBS_only, 1H context off | `cancelled:d_bias_reversed` | 7 |
| TBS_only, 1H context off | `rejected:shift_timeout` | 5 |
| TBS_only, 1H context off | `rejected:shift_segment_end` | 3 |
| TBS_only, 1H context off | `cancelled:data_hole` | 2 |

## 7. Limitations

- Bid prices only; the spread is a constant cost per trade, entries have no slippage, stop slippage is 0, and swap/financing is not modeled.
- Data: HistData clock inferred from the data (spec R-D1b); February to July 2023 excluded; holiday early closes are unexpected gaps (no patterns across them).
- Intrabar order is unknown on 5M candles; the conservative assumptions of spec R-K2, R-E3 and R-SM8 apply.
- The bootstrap treats trades as independent; clustered trades make the intervals too narrow.
- Multiple testing: see the trial count above. No Deflated Sharpe Ratio is computed (the edge-gate form for this setup, SQ-22, is open).
- Baselines simulate random orders independently, without the one-position chain.
- Yakitori's answers to YQ-1 to YQ-3 are pending; the defaults are in the spec.

## 8. Reproduce

```powershell
.venv/Scripts/sia mentor-report data/xauusd_5m.csv --source-timezone UTC `
    --slot-bounds data/xauusd_5m.uncertain.csv --config configs/mentor/xauusd.toml `
    --output reports/<new file>.md
```

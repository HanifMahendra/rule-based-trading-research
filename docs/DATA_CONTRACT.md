# Daily Market Data Contract

Each record represents one symbol's daily OHLCV bar.

| Field | Contract |
|---|---|
| `symbol` | Uppercase US-equity ticker, 1–10 letters/digits plus `.` or `-` |
| `timestamp` | UTC midnight for the represented market date |
| `open/high/low/close` | Finite, strictly positive decimal values |
| `volume` | Non-negative integer |
| `source` | Stable provider identifier |
| `adjustment_status` | `raw`, `adjusted`, or `provider_adjusted_unverified` |

Validation enforces `low <= open/close <= high`, unique `(symbol, timestamp)` rows,
chronological ordering, and business-day gap reporting. Weekends are not expected.
Exchange holidays are reported as potential gaps because an exchange-calendar
dependency is intentionally deferred. Gaps are never filled automatically.

Features calculated for row `t` may use the bar at `t` and earlier bars only. A
downstream order using close-derived features must therefore execute no earlier than
the next executable market event.

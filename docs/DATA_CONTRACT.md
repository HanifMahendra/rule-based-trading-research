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

Only closed bars are stored. Ingestion drops every bar whose close instant has not passed,
according to a per-asset-class market calendar (`market_data/calendars.py`): exchange sessions
via `exchange_calendars` (XNYS by default, including holidays and early closes), crypto 24/7,
FX 24/5 (Sunday 17:00 to Friday 17:00 New York) and metals (FX week, Sunday 18:00 open, daily
17:00-18:00 New York break). Daily bars close at the session close or the calendar's explicit
day boundary (00:00 UTC, 17:00 New York, or midnight New York). Intraday bars count as closed
at open + duration, which is conservative when a market halts inside a bar. FX/metals holiday
closures are an unmodeled ASSUMPTION.

Features calculated for row `t` may use the bar at `t` and earlier bars only. A
downstream order using close-derived features must therefore execute no earlier than
the next executable market event.

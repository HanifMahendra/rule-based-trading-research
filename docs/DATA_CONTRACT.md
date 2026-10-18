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
at open + duration, which is conservative when a market halts inside a bar.

FX/metals sessions are configurable ASSUMPTIONS: FX Sunday 17:00 to Friday 17:00 New York; gold
the same week with a Sunday 18:00 open and a one-hour break after 17:00 New York daily;
Christmas and New Year's Day (`MM-DD`, configurable) cover the trading day ending 17:00 New
York on that date, modeled as closed (default) or as thin sessions flagged by `is_thin`. They
must be validated empirically against Dukascopy gap patterns and adjusted once a broker is
chosen.

## Cache formats

Cache writers never replace an existing file. Format v1 (legacy) files live at
`cache/daily/<source>/<SYMBOL>.csv.gz` with a `<SYMBOL>.manifest.json`; they are read-only
history and are no longer produced by ingestion. Every ingestion run creates a new v2
snapshot directory `cache/daily/<source>/snapshots/<retrieved_at UTC>/`. Its manifests
(`format_version: 2`) add `snapshot_id`, `retrieved_at`, `timeframe`, the exact `request`
(provider, symbol, start, end, interval; or a CSV's name and SHA256), the provider's raw
corporate-action `provider_events`, and the `closed_bar_guard` calendar plus dropped labels.
v2 manifests must declare `validation_tier: RESEARCH_ONLY` explicitly; unknown formats fail.
A snapshot path can be passed directly as `--cache-dir`. Retrieval metadata proves identity
and request context, not historical availability.

Features calculated for row `t` may use the bar at `t` and earlier bars only. A
downstream order using close-derived features must therefore execute no earlier than
the next executable market event.

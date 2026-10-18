# Phase 3 accounting and execution specification

Status: design reviewed before implementation, 2026-09-06 (Asia/Jakarta).
Review: prescribed reviewer-level accounting/execution review performed by the implementing
agent during Phase 3; this is an internal design and second-pass implementation audit, not
an independent external review or approval for live trading.

## Scope and data eligibility

The first simulator is single-currency USD, long-only, fully funded, with fractional
synthetic units. No borrowing, shorting, interest, deposits, withdrawals, taxes, settlement
delay, limits/stops, auction queue, or intraday execution model is implied. Selling makes
simulation cash immediately reusable; this is not a real cash-account settlement model.
The ledger is an offline pure state machine; operational broker concurrency and crash
recovery remain Phase 10 responsibilities.

Existing Phase 1 Yahoo bars are back-adjusted OHLC. The cache does not persist the provider's
corporate-action attributes. Thus it cannot support raw-share accounting or cash dividends.
Require an explicit `synthetic_adjusted` mode and `adjustment_status=adjusted` on every bar.
Reject raw, unknown, and mixed adjustment status. Use the same adjusted unit for signals,
fills, and valuation. Do NOT credit dividends or change shares for splits again. Units and
average costs are synthetic, not actual historic shares or tax basis. Results carry
`production_validation_eligible=false` and the input SHA256.

Retrospective adjustments and the present-day selected universe mean that prefix-causality
tests alone cannot establish point-in-time data provenance or eliminate survivorship bias.
Raw prices plus dated actions, or archived data vintages and a historical universe, are
required before claiming deployable historical validation. No Phase 0–2 redesign is needed
to establish this research boundary.

## Event ordering and information boundary

UTC-midnight timestamps are session labels, NOT actual US exchange opening/closing times.
Logical events order lexicographically as `(session, OPEN)` then `(session, CLOSE)`.

1. At OPEN(t), execute orders submitted at CLOSE(t-1), using ONLY open(t) as reference.
2. Record a portfolio OPEN snapshot after all fills/rejections.
3. Mark every holding to close(t), record a CLOSE snapshot, then call the strategy with
   a copied OHLCV prefix ending at t and an immutable portfolio snapshot.
4. Record its fixed-quantity market orders for the next observed session. No fill at the
   same close. No next-open quantity sizing. Final-session orders expire unfilled.

Only validated OHLCV columns enter the callback; arbitrary precomputed features/labels
are excluded. Features must be built on that prefix. Callbacks are trusted research code,
not a security sandbox against a strategy that independently loads future data.

Require one bar per symbol per session and identical session sets for the chosen universe.
Reject duplicates, nulls, nonfinite prices, invalid OHLC, non-UTC/non-midnight labels and
asynchronous panels. Never forward-fill missing marks. Shared missing sessions cannot be
detected without an exchange calendar: “next” means next observed session, not a claim
about the next exchange trading session. No use of full-day high/low/volume to determine
an opening fill, including no volume participation check derived from future daily volume.
Unlimited liquidity is an explicit research assumption.

Process sells before buys, then by submission sequence; this reproducible rule is a
simulation convention, not an exchange guarantee. Orders that would overdraw cash after
fees, or sell more units than held, reject in full without side effects. No implicit
quantity clipping on a gap. End holdings remain marked; no invented terminal liquidation.

## Order and fill identity

Orders contain stable ID, symbol, side, positive quantity and decision session. Fills contain
stable ID, exact order identity, positive quantity/price, nonnegative fee, reference open,
and strictly later execution session. Each order may have multiple incremental fills in
the ledger, bounded by its quantity; the daily engine uses one all-or-nothing fill.
An exact repeat of a fill is a no-op. Conflicting content under a fill ID, changed order
content under an order ID, excessive cumulative fill quantity, and out-of-order new fills
raise before mutation. Snapshot event time prevents applying old fills after a later mark.
Fill IDs are scoped to the research run; the complete event tuple permits deterministic
replay. This does not promise durable exactly-once broker processing.

## Accounting equations and numerical contract

Use finite Decimal values with a fixed local precision of 34 and ROUND_HALF_EVEN; no binary
float arithmetic in the ledger. No per-share rounding to cents. Fractions and proportional
basis allocations may round at that precision. Full exits remove all residual basis.
Identity comparisons tolerate at most 1e-24 times the larger magnitude (minimum scale 1).

Let C=cash, Q=units, B=remaining fee-inclusive basis, R=realized PnL, f=fee,
p=fill price, q=fill units, m=mark. For a BUY:

    C' = C - q*p - f; Q' = Q+q; B' = B+q*p+f; R' = R

For a SELL:

    released_basis = B*q/Q (or exactly B on a full exit)
    C' = C+q*p-f; Q' = Q-q; B' = B-released_basis
    realized_increment = q*p-f-released_basis

Average cost is B/Q, including entry fees. Unrealized PnL is sum(Q*m-B).
Equity is C+sum(Q*m). At every marked state:

    equity - initial_cash == realized_PnL + unrealized_PnL

Fees are capitalized on entry and realized pro rata on sale; do not subtract fee totals
again from equity or PnL. A sale's PnL is a disposal-lot observation, not a whole-round-trip
trade. Win rate/profit factor use these net disposal observations; open lots are excluded.

Fill price is reference_open*(1+s) for buys and reference_open*(1-s) for sells, s=slippage
bps/10000, with 0<=s<1. Fee is fixed_fee+abs(q*p)*commission_bps/10000, charged per fill.
Slippage cost is abs(q*(p-reference_open)), informational because already embedded in p.
Report commissions and slippage separately and their sum as execution cost. Never deduct
slippage a second time. Defaults (1 bp commission, 5 bp slippage, zero fixed fee) are
research assumptions configurable per run, not hard live risk settings or broker pricing.

## Valuation and metrics

Every OPEN and CLOSE snapshot contains cash, positions, marks, realized/unrealized PnL,
equity, exposure, fee totals, slippage and running drawdown. Require fresh marks for ALL
holdings at the snapshot event. Initial capital is the first high-water mark.

    peak_t = max(initial_cash, equity_0, ..., equity_t)
    drawdown_t = 1-equity_t/peak_t

Daily return/volatility/Sharpe/Sortino use CLOSE snapshots only and prepend initial cash.
The first session is all cash (no pre-start signal). OPEN marks do not add return periods.
Also report maximum sampled-event drawdown (OPEN and CLOSE), separately from close-only
maximum drawdown. Neither measures unobserved intraday extremes.

Cumulative return = final_equity/initial_cash-1. Annualized return uses 252 observed daily
periods/year; volatility uses sample standard deviation (ddof=1)*sqrt(252). Sharpe uses
zero risk-free return and mean_daily_return/sample_std*sqrt(252). Sortino uses a zero
target and sqrt(mean(min(return,0)^2)) across ALL daily periods as downside deviation.
Undefined zero-denominator ratios and insufficient-sample volatility are null, not NaN
or infinity. Profit factor is null without any losing disposal; win rate null without
disposals. Breakeven disposals count in the win-rate denominator.
Complete loss contributes -100% once; subsequent zero-to-zero sessions have zero returns.
Recovery from zero equity is rejected because the scope excludes external cash flows.

Gross two-way turnover = sum(abs(fill_quantity*fill_price))/mean(initial_cash, close_equities).
Both buys and sells count, commissions do not. Also report gross traded notional and the
equity denominator; do not label this one-way regulatory fund turnover or annualize it.

## Transition invariants and acceptance tests

- Cash, units and remaining basis are nonnegative; all values finite; positive marks.
- Empty positions have zero basis and are removed; nonempty positions have positive basis.
- A fill's cash/basis/PnL equations reconcile; marks alone never alter cash, units or basis.
- Every event has monotone logical time; fills follow decisions and precede close marks.
- IDs bind immutable payloads; replay does not change cash, costs, units, or trade count.
- Failed fills return no new state; caller's immutable state remains unchanged.
- Equity identity holds across additions, partial exits, full exits and mixed symbols.
- Same prices/no costs imply unchanged equity; a flat-price round trip loses exactly costs.
- Gap-open affordability rejects without resizing; no same-close/final-bar execution.
- Future OHLCV mutations leave prior decisions, fills and snapshots unchanged; changing
  current-session high/low/close/volume cannot alter that session's OPEN fills.
- Input order permutation has no effect; missing held marks/panel bars fail closed.
- Metrics include first-session loss vs initial capital, gains followed by drawdown,
  monotone gains, no trades, breakevens, and disposal-level profit factor.
- Seeded randomized fills satisfy conservation identities at every transition; deterministic
  replay matches the original state; golden hand-calculated multi-fill examples agree.

## Design second pass (before coding)

Resolved double counting by fee-inclusive entry basis and embedded slippage. Resolved
same-bar leakage by logical events and fixed close-time quantities. Resolved average-cost
rounding residue by releasing all basis on full exit. Resolved stale valuation by aligned
panels and complete marks. Resolved duplicate partial fills by identity plus cumulative
quantity. Resolved overnight risk visibility by separate OPEN and CLOSE snapshots.
No known algebraic contradiction remains within the stated synthetic research scope.

Implementation second pass: 55 repository tests pass, including 250 seeded multi-symbol
transitions and exact replay, hand-computed partial/full exits, independent metrics,
zero-cost/flat-price conservation and future-mutation cases. Ruff and strict mypy pass.
The simulator passes its scoped acceptance criteria. Data-vintage, exchange-calendar and
operational broker guarantees remain excluded explicitly; no production validation is claimed.

Method references: [Backtrader next-bar market execution](https://www.backtrader.com/docu/order-creation-execution/order-creation-execution/)
and [QuantConnect adjustment modes](https://www.quantconnect.com/docs/v2/writing-algorithms/securities/asset-classes/us-equity/requesting-data).
These support the timing and adjustment cautions; the equations and chosen metric
conventions above are this project's explicit contract.

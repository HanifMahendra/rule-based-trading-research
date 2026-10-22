# Architecture Decision Log

## 2026-10-23 — Timedelta construction without NumPy deprecation warnings

**Context:** With the locked pandas 2.3.3 and NumPy 2.5.2, `pd.Timedelta(minutes=5)` and
`pd.Timedelta("5min")` raise NumPy's "generic unit" DeprecationWarning inside pandas (about
5,900 warnings per test run), which will become an error in a later NumPy.

**Decision:** the mentor code and its tests build durations as `pd.Timedelta(n, unit=...)`, or
from a `datetime.timedelta` or an offset. Values are identical: the main configuration rerun in
memory gives a trade log identical to run `20261019T185013945686Z-d6b2f7e9eb7f` (15,585 rows,
all columns, holdout hidden). Two warnings remain inside `exchange_calendars` at import; they
need a dependency update, which is the owner's decision.

## 2026-10-23 — `sia mentor-evaluate`: fixed evaluation of the mentor's forms (R-Q5)

**Context:** The owner asked for the evaluation to exist, tested on synthetic answers, before
the forms are sent, so the numbers follow mechanically from the answers.

**Decision (owner-approved):** format `mentor-evaluation/1` (spec R-Q5): precision per sample
set with a Wilson 95% interval and the parts named as wrong; recall with the predeclared ±15
minute rule, split by the mentor's "Akan entry?" answer; the bias-aligned detector setups of
the week the mentor did not mark (a count); the mentor's own CISD/Shift order with the YQ-5
definition. Forms are parsed strictly by their fixed headers (`REVIEW_COLUMNS`,
`RECALL_COLUMNS`) and fail closed. No outcome, R or expectancy is computed; a test checks that
the output has none.

**Consequences:** None for the backtest rules or results. The command runs once per set of
answers into a new directory.

## 2026-10-23 — Recall form records the CISD close candle (locked before sending)

**Decision (owner):** the recall form gets a column "Jam CISD close (WIB)" next to the Shift
time and the CISD level, with filling rules: every time is the 5M candle open time in WIB (as
TradingView labels candles), the sweep time is the first candle through the level, the CISD
close is the first candle that closes beyond the CISD line, and the same time is written when it
is the Shift candle. The evaluation reports the mentor's own CISD/Shift order with the YQ-5
definition (CISD candle earlier than the Shift candle / same candle / later). Locked before the
form is sent. The recall folder was rebuilt with the same seed (same week).

## 2026-10-22 — Recall week for the mentor (`sia mentor-recall-week`)

**Context:** The owner asked that recall be measured on one specific in-sample week, drawn with
a recorded seed from the weeks with complete bars, and that the mentor mark setups on plain
charts without detector marks before seeing any sample.

**Decision (owner request; details PROVISIONAL):** a week runs from Sunday 00:00 to Saturday
00:00 UTC and is complete when every 5M slot the metals calendar opens has a bar. Candidates lie
fully in sample, outside excluded ranges, and hold none of the sampled setups (`--avoid`). The
week is drawn with `random.Random(seed).choice` over the sorted candidates. Charts are plain 5M
candles per WIB half day. Matching rule, fixed before any answer: same side, penetration candle
opening within ±15 minutes of the mentor's sweep time; recall = detected / all marked setups.
Sample sets name the week and tell the mentor to finish it first (`--recall-week`).

**Result:** seed 20261024 over 2021-02-01 to 2025-02-11 (January 2021 left out as detector
warm-up): 127 candidate weeks; chosen 2022-11-07 to 2022-11-11 (WIB), 1,380 bars, 11 charts
(`artifacts/mentor/samples/recall_week_seed20261024/`, local). Both sample sets were rebuilt with
the same seeds and the week named; their rows are unchanged. The v1-versus-current comparison
moved into `random_seed20261022/`; the earlier scratch folder `2026-10-22/` was removed.

## 2026-10-22 — Open question YQ-5: CISD confirmed before the Shift

**Context:** In the bias-aligned sample (seed 20261023) four of ten setups had the CISD close
before the Shift. The mentor's steps read Shift, then CISD; R-DT8 counts the CISD confirmation
from the sweep-low candle on and does not require that order.

**Frequency (owner request, frequencies only):** current detectors on the data before the
holdout, in sample (2021-01-04 to 2025-02-11 without February–July 2023), sweeps with a shift
and a confirmed CISD: before the Shift 1,845 of 5,310 (34.7%), on the Shift candle 2,210
(41.6%), after 1,255 (23.6%). TBS: 1,327 / 1,596 / 842 of 3,765. TS: 518 / 614 / 413 of 1,545.
Placed orders of the main configuration: 271 before, 259 same candle, 43 after (of 573).
Sources (local): `artifacts/mentor/samples/random_seed20261022/detections_current_pre_holdout.csv`
(detector export of the data before 2025-02-12 at commit `235f698`) and the run
`20261019T185013945686Z-d6b2f7e9eb7f`.

**Decision:** Open question YQ-5 for Yakitori (spec section 11, mentor notes). No outcome, R or
expectancy by this order was computed, and the default (R-DT8) stays until Yakitori answers;
any change after that is a new trial with a new pre-registration.

## 2026-10-22 — `sia mentor-samples`: seeded detector samples for the mentor (R-Q4)

**Context:** The owner chose to clarify the rules with Yakitori first (decision b) and asked
for random detector samples with charts, reproducible from a seed.

**Decision (owner-approved):** `trading_agent.mentor.review` and `sia mentor-samples` draw `n`
rows with a seed from a `mentor-detect` export, within a date range and optional filters (side,
sweep type, bias-aligned, 1H context, shift and CISD reached). Fail closed for the holdout: a
range ending after the holdout start is refused before any data is read, only `in_sample`
rows are drawn, and the 5M bars are cut at the holdout start (a one-day margin before
validation, the exact cut after). Charts are plain SVG, so no plotting dependency is added.
Each set is a new directory (never overwritten) with `samples.csv`, the charts, `index.html`,
`review_template.md` (verdict per sample, plus the mentor's own setups for recall) and
`meta.json` (seed, range, filters, pool size, SHA256 of the inputs).

**Consequences:** The export `artifacts/mentor/xauusd_detections_v1.csv` predates two detector
commits and the rebuilt 5M file; recomputed on pre-holdout data with the current code it is
identical from 2024-01-12 on (only warm-up rows of 2024-01-02 to 01-11 differ), so samples use
2024-01-12 to 2025-02-11.

## 2026-10-22 — Holdout pre-registration checked inside `run_backtest`

**Context:** The audit found that only the CLI checked the pre-registration (R-V8); a direct
call of `run_backtest` with any approval text would have built and simulated the holdout for
any parameter set.

**Decision (owner-approved):** `load_periods` now also loads `[holdout_preregistration]`
(`EvaluationPeriods.holdout_registered`, at the default `SetupParams`); `run_backtest` raises
`PermissionError` before building any setup when an approval text is given and `params` does
not equal one of them exactly. `load_preregistered` moved from `backtest/runs.py` to
`periods.py`; the CLI's early check before reading data stays.

**Consequences:** No change without an approval text (the main run still gives 137 BE, 170 SL,
53 TP). A test pins the four R-V8 params ids, so a change of a `SetupParams` default fails the
suite instead of silently changing what the holdout may run. A caller who builds an
`EvaluationPeriods` with its own list can still bypass the check; that needs intent.

## 2026-10-22 — Documentation audit corrections (no behavior change)

**Context:** A read-only audit of `docs/NEXT_SESSION.md` against the repository (tests, git
state, trial log, a reproduction of the main run) confirmed its claims but found stale or
conflicting statements elsewhere.

**Changes (owner-approved, documentation only):**
- `AGENTS.md` and `README.md` no longer say the rule-based backtester is not implemented.
- `docs/PROJECT_STATE.md`: date, remote state (every commit up to `235f698` is on
  `origin/main`), the postponed owner decision and the next milestone.
- Spec section 11 had two sets of YQ-1/YQ-2 frequencies. Both come from the default run
  `d6b2f7e9eb7f`: 84 of 2,976 and 114 of 584 (19.5%) count in-sample plus February–July 2023
  (spec v0.7 scope); 81 of 2,888 and 113 of 573 (19.7%) count the in-sample range of v0.8, which
  excludes it. The v0.8 numbers are kept, the old ones are explained.
- The break-even question is now YQ-4 in the spec, the mentor notes and `NEXT_SESSION.md`.

**Consequences:** None for code or results. Open, for the next step: `run_backtest` itself
does not check the holdout pre-registration (only the CLI does).

## 2026-10-20 — Stage 6: in-sample report (holdout closed)

**Context:** Owner-approved report plan: fixed main result for the four pre-registered
configurations, the 48-run grid as description, walk-forward selection as a secondary analysis,
two random-entry baselines, bootstrap intervals, trial count. In sample only.

**Result (`reports/xauusd_in_sample_2026-10-20.md`, code `c849465`, clean tree):**
- All four main configurations have a negative expectancy after costs with 95% intervals below
  zero: ANY with 1H context −0.234 R per trade [−0.380, −0.085] over 360 trades; ANY without
  context −0.265 (521); TBS_only −0.374 (269) and −0.371 (397). Win rate 12–15% against a
  break-even win rate of 21–23%; about 38% of the trades leave at break-even.
- The real setup is not better than random entry with the same geometry and exits (ANY with
  context at the 53rd percentile of the bias-aligned baseline; TBS_only at the 5th–13th, i.e.
  worse). The bias-aligned and unfiltered baselines are almost identical, so the 4H bias adds
  nothing measurable here.
- Costs dominate: the median risk is about 2.0 price units, so the 0.30 spread costs about
  0.15R per trade; ANY with context moves from −0.154 (spread 0.20) to −0.379 (0.50).
- Walk-forward tuning does not add value (tuned −0.355 vs fixed −0.269 on the same test
  windows for ANY with context; no better for the others).
- The TS subset of ANY with context is +0.136 [−0.175, +0.465] over 98 trades: a post-hoc
  split among 369 trials with an interval spanning zero, not evidence.
- 369 mentor backtest runs are logged (368 distinct parameter sets). Not an edge-gate
  evaluation. Trade logs audited: net R recomputed from prices, exit prices consistent.

**Consequences:** No holdout run is made; whether to run the pre-registered holdout, and what
to change first, are owner decisions.

## 2026-10-20 — Holdout pre-registration (before any in-sample performance number)

**Context:** The owner approved the report plan with a fixed default configuration as the main
result and asked to pre-register the holdout before any in-sample number is computed.

**Decision (owner, R-V8):** the holdout will only evaluate `cancel_a = on`, `cancel_c = off`,
`spread = 0.30`, other parameters at the spec v0.8 defaults, for `sweep_variant ∈ {ANY,
TBS_only} × context_1h ∈ {on, off}` (params ids `d6b2f7e9eb7f`, `cd8e10ef5830`, `9be589245a3a`,
`0cf33d60a374`). The configurations are in `configs/mentor/xauusd.toml`, the spec and the
experiment log; the engine refuses any other parameter set for a holdout run before reading
data, even with an approval text.

**Consequences:** Tuning or grid results from the in-sample analysis cannot reach the holdout.

## 2026-10-20 — 2023 exclusion, rule c off, stage 5: engine (spec v0.8)

**Context:** The owner approved the state machine, allowed the push of `018142c` (remote
`main` = `018142c`), excluded February–July 2023 and made rule c a comparison variant.

**Decisions and actions:**
- *Excluded 2023-02-01 to 2023-07-31 (owner):* the HistData 2023 file misses 25.8% of the open
  5M bars there, 41–50% of every UTC hour from 10:00 to 20:00 and of 22:00–23:59 but 0.8% of
  00:00–08:00, so the sample would lean toward the Asian session. The range is reported
  separately like the problem period; the holdout boundary (2025-02-12) is unchanged.
- *Walk-forward (R-V7):* windows per clean in-sample block (2021-01 to 2023-01 and 2023-08 to
  2025-02): 6-month train, 2-month test, 2-month step, complete windows only (15 windows).
- *Rule c (owner):* default `cancel_c = off`; `any` remains a comparison variant; YQ-3 stays
  with Yakitori.
- *Performance:* `find_shift` recomputed the swing confirmation array on every call; caching it
  (and the candle close times) cut a full build-and-simulate pass from about 285 s to 1 s.
- *Engine (PROVISIONAL R-EN1 to R-EN5):* `mentor/backtest/` runs both sides with one position
  per instrument, labels periods, drops the holdout unless the owner's approval text is passed,
  writes every setup to a new run directory and logs each run as a trial with data hashes and
  the git commit. Variant grids are predeclared in the config (48 mandatory runs, 81 walk-forward
  combinations). `sia mentor-backtest` runs a grid.
- *First real run (default parameters, holdout hidden, 14 s):* in sample 573 placed orders, 30
  skipped while busy; frequencies of the same-candle shift (2.8%) and the widened stop (19.7%,
  median extra risk 17%, p90 47%) are in the spec. No performance number is reported before the
  report stage.

## 2026-10-20 — Data from 2021, frozen evaluation periods, stage 4: state machine (spec v0.7)

**Context:** The owner approved the detector stage, allowed the push of two commits (remote
`main` = `cc205db`), moved the evaluation range before the conflicting data, changed the
fill-through unit and set defaults for the first two Yakitori questions.

**Decisions and actions:**
- *Data:* HistData XAUUSD 2021–2023 added (no conflicting minutes; the London-minus-5 clock
  holds: the 07:30 payroll spikes fall exactly in the November mismatch weeks). 400,978 5M bars
  from 2021-01-03 to 2026-10-16. New finding: the 2023 file misses about four whole hours per
  day from February to July (518 one-hour holes); kept, flagged as degraded.
- *Periods (owner, R-V6):* evaluation 2021-01-01 to 2026-06-27; holdout from 2025-02-12 (the
  last 25% by time, 501 of 2,004 days); problem period from 2026-06-28, reported separately.
  Frozen in `configs/mentor/xauusd.toml`; `mentor/periods.py` rejects a drifted boundary. Reason:
  no backtest had run, so moving the boundary could not contaminate the holdout.
- *Fill-through (owner):* in price units, `fill_through_price ∈ {0, 0.01}`; the tick size stays
  0.001.
- *Yakitori defaults (owner):* the sweep candle may be the shift candle; the stop sits under
  the lowest low until the order (variant: the sweep low); invalidation uses the initial sweep
  low.
- *State machine (PROVISIONAL R-SM1 to R-SM12):* `mentor/strategy/` builds a setup per sweep
  (bias, shift, CISD, 1H context, stop, target, R:R after costs, with a recorded reason for
  every rejection) and simulates the order and position (cancellations a–e, fills, stop before
  target, gap opens, data holes, break-even). Tests cover every rule, mirror symmetry and prefix
  equivalence.
- *Finding (YQ-3):* in sample, rule c (any opposite CISD) cancelled 251 of 584 placed orders,
  more than were filled; 162 of them would have filled without it. `cancel_c ∈ {any, off}` is a
  variant until Yakitori explains the rule.

**Consequences:** Only frequencies were looked at, on the in-sample period; no performance
number has been computed. The one-position rule, the variant grid and the reports are the next
stages.

## 2026-10-20 — Mentor backtester stage 3: detectors (spec v0.6)

**Context:** Stage 3 of the rule-based backtester, under the owner's working mode (technical
decisions by the implementing agent, marked PROVISIONAL).

**Chosen approach:** `mentor/detectors/` holds pure, causal detectors on positional candle
arrays: candle direction and minor/intermediate swings, liquidity levels with first
trade-through indices (sparse table plus binary lifting), TS/TBS sweeps, shift, setup CISD and
generic CISD events, 4H bias, 1H context and Wilder ATR. Shorts run the long logic on mirrored
prices. Unexpected data holes split the series into segments that no pattern spans; liquidity
levels expire at a hole unless the hole's recorded price bounds prove they were untouched
(`<5M CSV>.uncertain.csv`, written by the HistData converter). `sia mentor-detect` exports one
row per sweep with its bias, context, shift and CISD for visual checks.

**Verification:** unit tests per detector on small synthetic candles, a brute-force check of
the trade-through search, mirror symmetry, and prefix equivalence on random walks (events known
by a cut are identical with or without the later data). On the real data (2024-01 to 2026-10):
10,456 sweeps (8,000 TBS, 2,456 TS), 4,966 aligned with the 4H bias. On 2026-09-30 the detectors
reproduce Yakitori's XAUUSD plan within the feed offset (sweep low 4,182.405 vs 4,183.2, CISD
4,188.445 vs 4,189.4, TP 4,202.045 vs 4,202.4); that setup was invalidated in HistData before a
shift (`docs/mentor-notes.md`, validation log).

**Consequences:** Data quality from June 2026 limits the holdout: re-sent minutes split July
and September 2026 into more than 100 segments each, so far fewer patterns are found there. The
spec's section 12 lists the new PROVISIONAL decisions R-D1f and R-DT1 to R-DT9.

## 2026-10-19 — HistData source, detector answers and new working mode (spec v0.5)

**Context:** The owner pushed the reviewed history (remote `main` = `db6c8c6`), replaced the
DNS-blocked Dukascopy with HistData.com, answered SQ-5 to SQ-21, added the mentor's examples and
changed the working mode.

**Decisions and actions:**
- *Data:* HistData XAUUSD M1 bid, 2024-01 to 2026-10-16 (12 archives, SHA256 in
  `data/raw/histdata/manifest.json`, not committed). `mentor/data/histdata.py` and
  `sia mentor-histdata` validate the M1 bars with the loader rules (generalized to any bar length
  that divides an hour), convert the clock, aggregate to 5M and write a UTC CSV plus manifest.
- *Clock (PROVISIONAL, R-D1b):* the data contradicts the stated fixed UTC-5; it is London wall
  time minus five hours (daily break, Sunday open and payroll spikes follow EU summer time; fixed
  UTC-5 would put 25,782 moving M1 bars in the daily break, London minus 5 puts none).
- *Data defects (PROVISIONAL, R-D1d, R-D1e):* 837 conflicting re-sent minutes since 2026-06-28
  are dropped with their 460 5M slots; a skipped source hour on each EU summer-time Sunday leaves
  the week-opening 4H candle incomplete.
- *Result:* 197,570 5M bars; 686 expected and 354 unexpected gaps (309 from excluded slots, 36
  holidays/early closes/outages, 9 short); 283 incomplete 1H and 195 incomplete 4H candles;
  136 of 145 week-opening 4H candles complete; the three TradingView candle open times are
  present and complete. XAUUSD `tick_size` = 0.001 (SQ-27).
- *Spec v0.5:* owner answers SQ-5 to SQ-21 (strict swings, minor 4H bias with neutral start,
  1H context on the candle containing the penetration, unswept 5M intermediate liquidity,
  disjoint TS/TBS with `sweep_variant ∈ {TBS_only, ANY}`, shift on the last confirmed minor
  swing high, CISD from the first candle of the run, placeholders for `min_rr`/spread/commission
  with spread sensitivity). Remaining agent proposals became PROVISIONAL and are listed in the
  spec's section 12.
- *Mentor material:* `docs/mentor-notes.md` and `docs/mentor-examples/` (six screenshots).
- *Working mode:* technical decisions are taken by the implementing agent, documented as
  PROVISIONAL; the owner is asked only about mentor-only questions, irreversible actions and
  cost/broker numbers (`AGENTS.md`).

## 2026-10-19 — Message fixes, LF messages, SQ-26 and grid confirmation

**Context:** Owner approved correcting two stale commit messages and answered SQ-26; the
owner verified the 4H grid in TradingView and asked for a Dukascopy download.

**Decisions and actions:**
- Two unpushed commit messages were corrected (the perf commit's golden-hash reference and the
  pivot commit's mention of `CLAUDE.md`). The earlier `--msg-filter` passes had written CRLF
  line endings on Windows; all unpushed messages were normalized to LF with a byte-level
  filter. Trees are identical before and after every pass (verified per commit); hash
  references were updated (mapping in the CLAUDE.md entry below).
- *SQ-26:* `fill_through_ticks` applies to entry limits and take-profit exits; the SL is a stop
  order that triggers on touch, with `sl_slippage_ticks` (default 0) for later
  (`sell_stop_triggered`, `buy_stop_triggered`, `stop_fill_price` in `mentor/prices.py`).
- *SQ-2 confirmed:* three TradingView candle open times (EST and EDT) are automated tests, as is
  the completeness of the week-opening candle whose first hour is an expected closure.
- *Dukascopy download blocked:* `npx dukascopy-node` failed with "fetch failed" and wrote an
  empty CSV (removed). The internet provider's DNS resolves `datafeed.dukascopy.com` to
  `block.myrepublic.co.id`; a public resolver returns the real address. The agent did not
  bypass the block; the owner decides how to obtain the data. SQ-27 (XAUUSD tick size) and the
  real-data checks wait for it.

## 2026-10-19 — Commit messages without attribution (second local rewrite)

**Context:** The owner requires that no pushed commit carries a co-author trailer or
Claude/Claude Code attribution. Sixteen of the seventeen unpushed commits carried a
`Co-Authored-By` trailer added by the implementing agent; `origin/main` carried none.

**Chosen approach:** With the owner's explicit permission, the unpushed commits were rewritten
with `git filter-branch --msg-filter`, which removed the trailers and corrected the message of
the vision commit (it still said it added `CLAUDE.md`). Every rewritten commit has the same tree
as before (verified per commit); only messages and hashes changed. The backup ref was deleted
after verification. `AUDIT.md` now names the auditor by role ("agen implementasi") instead of
by model, and hash references were updated (mapping in the CLAUDE.md entry below).

**Consequences:** Agents add no attribution trailers to commits in this repository.

## 2026-10-19 — Closed-window fillers, epsilon and fill strictness (SQ-24, SQ-25)

**Context:** Owner answers after stage 2 review.

**Decisions:**
- *SQ-24 (supersedes the stage 2 fail/drop option):* flat zero-volume bars inside
  calendar-closed windows are dropped and counted (`closed_session_flat_bars_dropped`). A bar
  with movement or volume inside a closed window fails the load with a message that the
  calendar assumptions probably do not match the source. The `closed_session_bars` parameter
  and the `--drop-closed-session-bars` flag are removed.
- *SQ-25:* price comparisons use an absolute epsilon of `1e-6` (`mentor/prices.py`). Fill
  strictness is separate: `fill_through_ticks` (default 0 = touch fills, variant 1 tick) with a
  per-instrument `tick_size` (`InstrumentSpec`, which rejects an epsilon of half a tick or more).
- R-D5 loader validation and the time-based 25% holdout are confirmed by the owner.
- The backup ref `refs/original/refs/heads/main` from the CLAUDE.md rewrite was deleted with
  the owner's approval.
- *Push policy addition:* before any push the owner reviews `git grep -i claude` and the full
  messages of every commit to be pushed; commits must carry no co-author trailer or
  Claude/Claude Code attribution.

**Consequences:** Spec v0.3. The XAUUSD tick size (SQ-27) and whether TP exits also use
`fill_through_ticks` (SQ-26) are open.

## 2026-10-19 — Mentor backtester stage 2: 5M loader and 1H/4H resampling

**Context:** Owner approved the module plan (`src/trading_agent/mentor/`) and answered SQ-1 to
SQ-4: Dukascopy XAUUSD 5M bid in UTC; TradingView forex/metals grid anchored at 17:00 New York;
incomplete higher-timeframe candles never signal; 25% holdout and 6/2-month walk-forward.

**Chosen approach:** `mentor/data/loader.py` validates a 5M CSV fail-closed (spec R-D5): an
explicit source timezone, offset/no-offset mixing rejected, DST-ambiguous local times rejected,
5-minute grid, exact duplicates removed and reported, conflicting duplicates and disorder
rejected, exact OHLC sanity checks. Gaps are reported, never filled, and classified against the
market calendar. Bars inside calendar-closed windows fail the load unless explicitly dropped
(SQ-24). `sessions.open_mask` evaluates the calendar once per UTC hour, which is exact for
`WeeklyOtcCalendar` because every schedule edge is a whole New York hour (tested against
per-instant `is_open` across both DST changes and the holiday closures).
`mentor/data/resample.py` assigns each bar to a candle by New York wall-clock minutes since the
anchor, so the UTC grid follows daylight saving time. A candle is complete when its bar count
equals the calendar's expected count; buckets with expected bars but no data are listed as
missing, never fabricated. `compare_with_reference` and `sia mentor-verify-htf` compare candles
with OHLC values copied from TradingView; `sia mentor-load` prints a JSON summary in UTC and WIB.

**Alternatives considered:** Per-instant calendar calls (about 19 µs each, roughly 20 s for ten
years); emitting NaN rows for missing candles; silently dropping closed-session bars.

**Consequences:** No new dependency. Verified on synthetic data only; the real CSV and the
TradingView comparison are pending. Loader sanity checks compare raw values exactly; the
owner's epsilon rule (R-E9) applies from the detector stage on.

## 2026-10-19 — CLAUDE.md is local only; unpushed history rewritten

**Context:** The owner decided that `CLAUDE.md` must never be on GitHub. It was tracked in three
local commits, none of them pushed: `git ls-remote origin` showed `main` at `d296402`, which
does not contain the file.

**Chosen approach:** With the owner's explicit permission for unpushed commits only, the 13
local commits after `d296402` were rewritten with
`git filter-branch --index-filter 'git rm --cached --ignore-unmatch CLAUDE.md'`. Each rewritten
commit differs from its original only by `CLAUDE.md` (verified per commit). `CLAUDE.md` stays
on disk and is git-ignored. The project direction it summarized is in `AGENTS.md` and
`docs/decisions/001-pivot-to-rule-based-setup.md`. The root ignore rule `data/` became `/data/`,
because the unanchored pattern also ignored any source package named `data/`.

**Hash mapping (original → current, after this rewrite and the message rewrites above):**
98f5fb4 → 5ed3b28, 2975ec5 → 5af0bc8, 9f47fbd → f9e05e2, 9dc6952 → 6f15164,
6626665 → e0532b6, 540b127 → 7561434, b6239c3 → 5ec11b0, d958b3a → 5dcb8e8,
198f9fe → 5eae3c5, b6c9479 → 600f4e6, 3a57aa5 → 92180f7, b0f3c35 → 1ef55fa,
a40ff81 → 08c7e4d. References in `AUDIT.md`, this log and `test_v1_equivalence.py` use the
current hashes.

**Consequences:** The remote history is untouched. The local backup ref was deleted with the
owner's approval.

## 2026-10-19 — Pivot to the mentor's rule-based setup (decision 001)

**Context:** The owner replaced the ML-first direction of `VISION.md` with the mentor's setup
codified as rules. Full record: `docs/decisions/001-pivot-to-rule-based-setup.md`.

**Chosen approach:** Owner decisions are recorded as numbered files under `docs/decisions/`;
this log keeps a short pointer entry for each. The setup specification is
`docs/setup-spec.md`, the source of truth for the rule-based code. Superseded sections of
`VISION.md`, `DESIGN_STEP8.md`, `ROADMAP.md`, `PROJECT_STATE.md`, `AGENTS.md` and `README.md`
carry the note "Superseded by docs/decisions/001"; nothing was deleted.

**Consequences:** Current phase is a rule-based backtester without ML, on XAUUSD then US30 at
4H/1H/5M from one broker's 5M CSV. `RULES.md` is unchanged, including the edge gate. No code has
changed.

## 2026-10-18 — Local CI workflow and secret scanning (Step 7)

**Context:** Audit B-4: there was no CI or automated secret scanning. The owner asked for the
workflow to be prepared locally, without pushing.

**Chosen approach:** `.github/workflows/ci.yml` installs the exact Windows/CPython 3.12 lock and
runs `pip check`, ruff, strict mypy and pytest with coverage on `windows-latest`. A second job
on `ubuntu-latest` downloads gitleaks v8.30.1, verifies the release checksum, and scans the full
history (`fetch-depth: 0`) with redacted output. It uses no third-party action beyond
checkout/setup-python, so it needs no license key. `scripts/scan-secrets.ps1` runs the same
scan locally.

**Verification (local):** the CI-equivalent commands pass (180 tests, coverage 95%). gitleaks
8.30.1 found no leaks in the git history. A directory scan found 12 `generic-api-key` matches,
all in third-party code under the ignored `.venv/` and none in project files. The workflow
itself has not run on GitHub; that requires the owner's permission to push.

## 2026-10-18 — Step 8 design document (design only)

**Context:** The owner asked for a design replacing the cancelled equity PIT-1 and the old
Phase 6 plan, explicitly covering a short-capable ledger with margin, leverage, swap/rollover
and funding, a Binance parser for millisecond and microsecond timestamps, and Dukascopy access
without an official API.

**Chosen approach:** `DESIGN_STEP8.md` defines instrument specifications, cost and carry models,
ledger v2, historical and live pipelines, train–serve skew validation, the detector contract
(`anchor_time` versus `confirmed_at`) and order, the (a)→(b)→(c) model plan, and a proposed
roadmap for phases 6–17. External facts not verified in this session are marked TO VERIFY.
Conventions are marked ASSUMPTION.

**Consequences:** Nothing is implemented. The roadmap table remains the old plan until the owner
approves the proposal; the open questions are listed in the design.

## 2026-10-18 — Parallel random-entry contention diagnosis

**Context:** The Step 3 run averaged about 16 s per random-entry run under 15 workers, against
about 4 s in a single process. The owner asked for a cheap diagnosis only.

**Findings:** The machine is an AMD Ryzen 7 7730U laptop CPU with 8 physical cores and 16
logical processors (SMT), with 15.4 GB RAM. Throughput for the momentum-v1 random-entry
profile on the equity testbed (each run includes worker spawn and import time):

| Workers | Runs | Wall, env unset | Wall, `OMP/MKL/OPENBLAS_NUM_THREADS=1` | Throughput (unset / set) |
|---:|---:|---:|---:|---:|
| 1 | 3 | 13.2 s | 14.9 s | 0.23 / 0.20 runs/s |
| 4 | 8 | 22.4 s | 24.1 s | 0.36 / 0.33 runs/s |
| 8 | 16 | 30.0 s | 31.3 s | 0.53 / 0.51 runs/s |
| 15 | 30 | 45.6 s | 44.6 s | 0.66 / 0.67 runs/s |

The thread variables make no measurable difference: the workload is pure Python and Decimal,
not BLAS. Scaling is sublinear (2.9x at 15 workers). This is consistent with SMT sharing 8
physical cores, all-core clock reduction on a power-limited U-series CPU, and per-worker spawn
overhead. After the change, the re-measurement was 30.7 s (8 workers) and 47.5 s (15), unchanged
within noise.

**Chosen approach:** Workers inherit `OMP_NUM_THREADS`, `MKL_NUM_THREADS` and
`OPENBLAS_NUM_THREADS` = 1 (restored in the parent afterwards) as a safe default. No further
optimization, by owner instruction. Using about 8 workers gives most of the throughput with half
the processes.

## 2026-10-18 — Documentation aligned with code (Step 6)

**Context:** Audit findings D-1 to D-6 listed documentation claims that differed from code.

**Chosen approach:** D-1: cache-retention claims now note that code enforces them since Step 2.
D-2: the README states that Yahoo corporate-action events are recorded verbatim in manifest v2,
not interpreted. D-3: "point-in-time feature engineering" becomes "causal (prefix-only)"
wherever it described Phase 2. Point-in-time remains the requirement in `RULES.md` rule 8.
D-4: `trading_halted`/`broker_mode` are described as reserved settings. D-5: PostgreSQL is
described as dormant by owner decision. The 2026-09-05 decision below remains the long-term
intent but has no implementation consequence today. D-6: the roadmap's auto-push and
"continue automatically" clauses were already replaced in Step 0; no other occurrence
remains. Decision-log entries are history and are superseded, never rewritten.

**Consequences:** `AUDIT.md` gains a follow-up status table; the audit body remains the
snapshot at `d296402`.

## 2026-10-18 — Code cleanup (Step 5)

**Context:** Audit findings C-3, C-4, C-6 and B-2.

**Chosen approach:** `prepare_bars` moves to `market_data/panel.py` (still re-exported by
the engine), and exclusive JSON writing moves to `artifacts.py` (`report.write_report` and
`_encode` delegate). Research ML therefore no longer imports backtest modules. `build_examples`
validates the panel once instead of twice, with outputs unchanged. Model identity v2 hashes every
file that shapes inputs, labels or estimators (`ml/models.py`, `ml/data.py`,
`features/engine.py`, `market_data/panel.py`) and records `identity_version: 2`, so model IDs of
new runs differ from the Phase 5 IDs by design. The CLI logger component is `cli`. Online
Alembic migrations refuse the committed placeholder password (offline DDL may still use it).
The unused `environment`, `broker_mode` and `trading_halted` settings are documented as
reserved. Validation error paths gain tests.

**Not changed:** The broad `except Exception` in the ML experiment runner stays: every
failure is persisted and forces a nonzero exit, and narrowing it would change failure
semantics of an accepted phase.

**Verification:** 179 tests, coverage 95%; the v1 golden report hash and real-cache
equivalence checks are unchanged; offline DDL generation still passes.

## 2026-10-18 — Owner checkpoint decisions after Step 3

**Context:** The owner reviewed Steps 0–4 and resolved the open questions.

**Decisions:**
- *Edge gate:* the vision's "DSR > 0" is corrected. The gate requires a walk-forward,
  out-of-sample Sharpe above the 95th percentile of the matched random-entry distribution AND
  a Deflated Sharpe Ratio ≥ 0.95, on a target instrument (`RULES.md` rule 17). A high DSR
  without beating random entry indicates universe exposure or drift, not skill. Suite v2
  reports now carry `edge_gate_criteria` with `counts_as_edge_gate: false`, because its
  full-period in-sample scope cannot satisfy the gate.
- *Audit size:* random-entry seeds keep summary statistics only by default; full audits stay
  for named candidates. `--random-entry-audit` enables seed audits explicitly, and `--no-audit`
  still drops candidate audits.
- *FX/gold calendars:* configurable defaults (FX Sunday 17:00 to Friday 17:00 New York; gold
  with a one-hour break after 17:00 New York) plus Christmas/New Year windows modeled as closed
  (default) or thin. These remain assumptions, to be validated against Dukascopy gap patterns
  and adjusted to the chosen broker.
- *Language:* repository documents stay in English; communication with the owner is Indonesian.
- *Environment:* OneDrive sync is disabled for this folder by the owner. Agents must not change
  any OneDrive setting.

## 2026-10-18 — Baseline suite v2 and the random-entry null model (Step 3)

**Context:** Audit findings A-4/A-5. v1 baselines resize daily (inflated fills, costs and a
disposal-level win rate), and there was no single-asset benchmark or random-entry
distribution. The owner approved spy_hold-v1, an equal-weight benchmark, v2 baselines with a
10% band, random_entry-v1 with at least 200 seeds and percentiles, and round-trip metrics, all
asset-agnostic. v1 stays intact.

**Chosen approach:** New classes in `backtest/benchmarks.py` reuse the factored v1 signal and
sizing functions. A zero band reproduces v1 exactly (tested). The random-entry null model is a
per-symbol two-state Markov chain matched to each timing strategy's realized post-warm-up
exposure, mean round-trip holding, warm-up and band, with seeded per-symbol PCG64 streams so
results do not depend on worker count. Round trips run from a zero position back to zero. The
Deflated Sharpe Ratio counts the named variants as trials. `--suite v2` writes a report
(`report_version` 2, scope labeled full-period in-sample) and appends every named experiment,
or a failure, to `artifacts/experiments/log.jsonl`. v1 remains the CLI default.

**Alternatives considered:** One shared random distribution for all strategies (ignores
exposure differences); i.i.d. daily coin flips (unrealistic holding periods); Monte-Carlo
resampling of strategy returns (tests path luck, not entry timing).

**Consequences:** On the equity testbed, no timing strategy exceeds the 95th percentile of its
matched random-entry Sharpe distribution (30–38.5th percentile). See `BASELINES_V2.md`. This
is infrastructure validation, not the target-instrument gate. Random-entry runs take about
16 s each under 15-way parallelism (1,331 s total); faster batch evaluation may be needed for
walk-forward gates. Short-side tests await a ledger that supports shorts.

## 2026-10-18 — Backtest performance with exact v1 equivalence (Step 4)

**Context:** Audit finding C-2. The random-entry distribution (Step 3) needs hundreds of
full simulations, but the v1 comparison took 113.7 s on the 17,448-bar testbed. The owner
required equivalence tests against v1 and timings before and after.

**Chosen approach:** (1) An append-only fill index cached outside the dataclass fields
(`_FillIndex`) replaces two full history scans per fill. Only the lineage tip uses or extends
it, so branching from an older ledger rebuilds an exact index, and equality, `asdict` and
reports are unchanged. (2) The engine computes session row blocks once and converts prices
to `Decimal` once from the same float64 values. It passes `bars.iloc[:n]` copies instead of a
boolean-mask copy per session. (3) Baselines select each symbol's closes from one
`pd.factorize` pass and numpy arrays. The v1 signal rules are factored into
`signal_active`/`target_quantity` for reuse by later versions, without behavioral change.

**Verification:** The real-cache v1 comparison report is byte-identical before and after
(SHA256 `5a0dc328…0623`, 66,978,156 bytes). New tests compare the indexed ledger with a
verbatim copy of the v1 history scan over 600 seeded steps with replays, conflicts, partial
fills and branches (every decision branch asserted). They also compare engine histories and
baseline decisions, including shuffled histories, with the v1 code, and they pin the
synthetic v1 report SHA256 produced by the pre-optimization commit `f9e05e2`.

| Run (Windows, CPython 3.12, one process) | Before | After |
|---|---:|---:|
| buy_hold run+evaluate | 5.22 s | 1.61 s |
| momentum run+evaluate | 34.17 s | 4.13 s |
| mean_reversion run+evaluate | 18.24 s | 3.03 s |
| trend run+evaluate | 46.19 s | 4.11 s |
| compare_baselines (all four) | 110.22 s | 15.20 s |
| + write_report | 3.45 s | 3.81 s |
| total | 113.67 s | 19.00 s |

**Consequences:** The remaining time is dominated by Decimal ledger validation, which is
intentional. Report serialization via `asdict` is unchanged.

## 2026-10-18 — Versioned, never-overwritten cache with manifest v2 (Step 2)

**Context:** Audit findings C-1/D-1: `write_cache` silently replaced files on re-ingestion,
so documented input hashes were reproducible only by manual discipline, and provider
corporate-action events were discarded (A-2). The owner approved manifest v2 and versioned
caches on 2026-10-18, provided the existing files stay untouched.

**Chosen approach:** Each ingestion run creates a new snapshot directory named by its UTC
request time (`mkdir` without `exist_ok`). Files are published exclusively: a completed
temporary file is renamed (Windows) or hard-linked (POSIX) into place, which fails rather than
replaces. Manifest v2 adds retrieval time, request, timeframe, verbatim provider events,
closed-bar guard details and an explicit research tier, and it is serialized before any file
is written. The v1 writer remains for fixtures but now refuses to overwrite. Readers accept
v1 (legacy default tier) and v2 (tier required); any other version fails closed.
`.gitignore` now excludes all of `data/`.

**Alternatives considered:** Content-addressed file names in one directory (breaks the
existing `--cache-dir` glob readers); `--replace` flags; a database-backed store (PostgreSQL
stays dormant by owner decision).

**Consequences:** Snapshot directories can be passed directly to `backtest` and
`ml-research`. A failed multi-symbol run leaves a partial snapshot, which still verifies per
file, and it must not be mistaken for a complete universe. Raw provider HTTP responses are
not yet stored; the Step 8 design decides raw-response retention for the new sources.

## 2026-10-18 — Closed-candle guard on replaceable market calendars (Step 1)

**Context:** Audit finding A-3: `sia ingest` defaults to today's local date, so a run during
the US session (about 20:30-04:00 WIB) could cache Yahoo's in-progress bar as if it had closed.
The owner approved `exchange_calendars` and a per-asset-class calendar interface.

**Chosen approach:** A `MarketCalendar` protocol (`is_open`, `daily_close`) with
implementations for exchange sessions (`exchange_calendars`, XNYS default), crypto 24/7,
FX 24/5 and metals, each with an explicit `DayBoundary`. `drop_unclosed_bars` removes bars
whose close is after an injected, timezone-aware `now`, only as a trailing suffix, and fails if
nothing remains. Ingestion requires `calendar` and `now` keyword arguments, so no caller can
skip the guard. Intraday closes are `open + duration` (never early). The removed labels travel
on `NormalizedMarketData.dropped_unclosed`, and the v1 manifest format is unchanged.

**Alternatives considered:** `pandas_market_calendars` (wraps `exchange_calendars`); a
fixed 16:00 New York cutoff; rejecting the whole download instead of dropping the suffix.

**Consequences:** FX/metals holiday closures and broker-specific sessions are unmodeled
assumptions to revisit in the Step 8 design. Unknown or holiday labels on an exchange
calendar fail closed. The existing cache was not re-ingested and is unchanged.

**Verification:** 131 tests (12 new), ruff, strict mypy (29 files); coverage 93%.

## 2026-10-18 — Owner vision pivot, model-agnostic agent rules and push policy

**Context:** A new implementing agent audited the repository (`AUDIT.md`). The owner then
redefined the project's target and working rules and approved an ordered remediation plan.

**Chosen approach:** Record the owner's direction in `VISION.md` as the primary reference:
explainable SMC/ICT concept detectors feeding ML, then an ablation-gated chart CNN, on
BTCUSDT, ETHUSDT, EURUSD, USDJPY and XAUUSD at 1h/4h with daily context. US equities become a
frozen infrastructure regression testbed. Equity PIT-1 is cancelled and replaced by a Step 8
design document. `AGENTS.md` becomes the model-agnostic rule source; `CLAUDE.md` imports it.
References to "Astra" (the previous ChatGPT model) are neutralized: model-specific
instructions become neutral, and governance roles keep their rules under the names
"reviewer" and "owner approval". `RULES.md` gains challenger-only retraining, recorded owner
approvals, the random-entry edge gate before adaptive work, closed-candle-only features and
aggregated USD exposure.

**Supersedes:** the 2026-09-05 "Private milestone remote" policy of pushing after phase
acceptance. Commits are now local and small, one per step; pushing requires the owner's
explicit permission. The roadmap's "continue automatically" clause is replaced by owner checkpoints.

**Alternatives considered:** Keep the equity target and PIT-1; keep model-named review roles;
maintain separate, divergent rule files per agent.

**Reason:** One rule source avoids divergence between agents. Neutral roles preserve the
review requirements independently of which model is used.

**Consequences:** Existing equity results, caches and v1 strategies remain unchanged.
Phases 6–17 await revision in the Step 8 design. TTrades definitions await the owner's Pine
Script; detector definitions will be marked CONFIRMED or ASSUMPTION.

## 2026-09-07 — Explicit research-only Phase 5 and mandatory provenance remediation

**Context:** The operator approved Phase 5 on the existing retrospectively adjusted cache,
provided research/production distinctions are enforced in code and the cache is retained.

**Chosen approach:** Introduce DatasetTier and bound DatasetEvidence, with a central
fail-closed guard covering production validation/readiness/model selection, champion
promotion, validated-edge/OOS certification claims and RL/paper-production/live decisions.
Legacy and new caches are RESEARCH_ONLY. Claimed certification in this cache format fails;
even a certified enum cannot authorize protected uses while the trusted verifier is absent.
Examples, models and predictions cannot be relabelled into certified wrappers. Backtests,
training, prediction and CLI checks use the common policy before their relevant side effects.

Implement the predeclared `PHASE5_METHODOLOGY.md`: 12 dimensionless causal features,
five-session DOWN/FLAT/UP labels with inclusive +/-1% band, whole-session expanding folds,
label-end purges, train-only scaling, fixed small LR/RF/XGBoost models, classification and
reliability diagnostics against a train-frequency benchmark. Retain local hashed research
artifacts with no ranking, promotion, trading adapter or production loader.

**Alternatives considered:** Prose warnings alone; a user-editable certification boolean;
discarding the useful cache; silently upgrading Phase 1 into a complete as-of data service;
selecting a winner on outer-fold scores or treating 2025+ as pristine holdout evidence.

**Reason:** Code-level use gates permit useful research engineering without converting
retrospective observations or current-universe selection into production-valid evidence.
Hashes establish identity, not historic availability. The existing causal feature and
accounting components remain intact; cache reads now parse exactly the bytes verified.

**Consequences:** PIT-1 must establish immutable raw snapshots, provider/retrieval metadata,
adjustment and corporate-action history, event/known-at semantics, version/parent hashes,
reproducible as-of construction, historical universe coverage and independently audited
certification bound to data and protocol. Missing evidence cannot be invented retroactively.
Human promotion and deterministic safety gates remain separate after certification.

**Contamination flags:** Overlapping labels and correlated symbols are not independent
samples. Phase 4 already examined 2025+, so that period is not a pristine project holdout.
Research choices (features, thresholds, model settings, folds) are not an approved production
protocol. Later production evaluation needs a freshly frozen prospective/certified holdout.
The Phase 5 exception does not silently waive Phase 6's original point-in-time acceptance;
its research-scope extension or PIT-1 priority is the next material scope decision.

**Verification:** 119 tests; lint and strict typing (28 source files); 91% total coverage;
central governance and cache 100%. Twelve historical research fits pass, 24 artifact hashes
match, all existing cache/manifest bytes are unchanged, and real-cache production validation
fails while research training is allowed. Exact ML dependency lock and `pip check` pass.
See `PHASE5_RESULTS.md`. No champion, execution authorization or validated-edge claim.

## 2026-09-06 — Deterministic research comparison and Phase 5 scope gate

**Context:** Reviewed accounting now permits credible implementation comparisons, while
the existing cached data still cannot certify historical as-of inputs or universe selection.

**Chosen approach:** Add four untuned, versioned baselines through the same causal engine,
with full JSON audits and explicit ineligibility for production validation. Pause at the
documented Phase 5 data-methodology decision before interpreting ML evaluation as leakage-
audited evidence. Retain the concrete proposed fold/label/preprocessing contract for review.

**Alternatives considered:** Automatically treat synthetic backtests as sufficient historical
validation; silently expand Phase 1 into a provenance and corporate-action data service.

**Reason:** Both alternatives would change the project's evidentiary or architectural scope.
The operator can choose research-only ML explicitly or prioritize the data expansion.

**Consequences:** Four strategies are available for offline research; no production policy
or ML artifact is created. Reports preserve orders, fills, dispositions and valuations, are
excluded from Git, and refuse overwrite. Keep one accepted plus at most two stress reports.

**Verification:** 72 tests, lint, strict typing and a full eight-symbol 2018–2026 comparison
pass. Complete-loss return metrics now handle an absorbing zero balance without division
by zero or inventing recovery.

## 2026-09-06 — Preserve CSV universe parsing through settings loading

**Context:** CLI setup testing proved that loading the committed environment template fails:
settings JSON decoding occurs before the existing CSV field validator.

**Chosen approach:** Annotate only this field with `NoDecode`; retain the validator and all
safety defaults. Set the settings dependency floor to the already locked/tested 2.15 API.

**Alternatives considered:** Change the documented environment format to JSON; disable
decoding globally; leave the CLI broken for users following the README.

**Reason:** This is a narrow regression fix, not a redesign of Phase 0–2.

**Consequences:** The existing comma-separated `.env.example` loads; real-template regression
coverage supplements direct-constructor tests. No credentials or other settings are changed.

## 2026-09-06 — Reviewed offline accounting and execution contract

**Context:** Phase 3 must not inherit midnight session labels as real execution timestamps,
double-count costs, or treat retrospectively adjusted prices as raw historical shares.

**Chosen approach:** Implement `PHASE3_SPEC.md` after an internal design second pass: logical
OPEN/CLOSE events, next-observed-open fixed-quantity fills, immutable Decimal ledger,
fee-inclusive average basis, bounded incremental fills with exact replay protection,
complete marks, and explicitly defined research performance metrics.

**Alternatives considered:** Same-close fills; binary float money; automatic gap sizing;
raw-share dividends/splits inferred from cached adjusted prices; immediate broker coupling.

**Reason:** These choices satisfy conservation and temporal invariants with testable semantics
and preserve the existing ingestion/feature architecture. No new dependency or schema is needed.

**Consequences:** The engine requires explicit synthetic-adjusted mode and marks every result
ineligible for production validation. Unlimited opening liquidity, fractional synthetic units,
immediate reuse of sale cash, aligned sessions, zero risk-free return, and 252 observed
periods/year are declared simulation conventions. No operational execution guarantee follows.

**Verification:** 55 tests pass, including partial/full exits, identity-conflict rejection,
exact replay, 250 seeded transitions, future-mutation tests and independent metric oracles.

## 2026-09-05 — Private milestone remote

**Context:** The verified Phase 0–2 state initially existed only in the isolated local
repository. The enclosing parent repository is unrelated and contains user work.

**Chosen approach:** Use a private GitHub repository named
`HanifMahendra/SelfImprovingAiTradingAgent` as `origin`. Commit and push only after phase
acceptance checks pass.

**Alternatives considered:** Keep the project local-only; attach it to the parent remote;
create a public repository.

**Reason:** A private, project-specific remote gives recoverable milestone history without
exposing the work or affecting unrelated parent files.

**Consequences:** Ignore rules are part of the safety boundary. Credentials, local runtime
state, market-data caches, and model binaries must never enter commits.

## 2026-09-05 — Isolated repository and Python packaging

**Context:** The empty project directory was nested inside an unrelated, dirty Git worktree.

**Chosen approach:** Initialize an independent Git repository and use a `src/`-layout
Python 3.12 package managed through `pyproject.toml` and a local virtual environment.

**Alternatives considered:** Reuse the parent worktree; use Docker; use a flat package.

**Reason:** Isolation protects unrelated user files, while native tooling satisfies the
local-first and zero-cost constraints.

**Consequences:** Git commands must run from this directory. Docker is not required.

## 2026-09-05 — PostgreSQL plus deterministic file cache

**Context:** Structured operational state ultimately requires PostgreSQL, while early
research ingestion needs to work without a running database.

**Chosen approach:** Define migration-driven PostgreSQL tables and store normalized daily
bars in checksummed gzip CSV cache artifacts. Database persistence is a later adapter.

**Alternatives considered:** SQLite as a second operational database; Parquet/pyarrow;
database-only ingestion.

**Reason:** This avoids divergent SQL behavior and an unnecessary large dependency while
keeping Phase 1 independently testable.

**Consequences:** Cached CSV is not the future operational source of truth. PostgreSQL is.

## 2026-09-05 — Credential-free sources behind a provider boundary

**Context:** Phase 1 needs a zero-cost, credential-free bootstrap source.

**Chosen approach:** Implement Yahoo chart JSON (default) and Stooq daily CSV behind a
protocol and provider-neutral normalizer/cache. Also support explicit local CSV ingestion.

**Alternatives considered:** Unofficial Yahoo wrappers; API-key-based free tiers.

**Reason:** Both require no secret. Yahoo supplies adjusted close and corporate-action
events; the adapter applies the adjustment ratio to all OHLC values. Provider ambiguity is
retained as metadata rather than silently claiming fully adjusted prices.

**Consequences:** These unofficial endpoints have no availability guarantee. Stooq data is
tagged `provider_adjusted_unverified`; Yahoo data is adjusted consistently but remains
subject to provider corrections. Local CSV remains the reproducible fallback.

## 2026-09-05 — Point-in-time close-bar feature semantics

**Context:** Indicators need a precise information-time contract.

**Chosen approach:** A feature row at `t` uses OHLCV at or before the close of `t`. It is
eligible only for decisions executed after that close. Rolling calculations require full
warm-up windows and leave unavailable values as `NaN`.

**Alternatives considered:** Shift every feature by one row; backfill warm-up values.

**Reason:** This preserves maximum information without look-ahead and makes execution
timing an explicit downstream responsibility.

**Consequences:** Phase 3 backtests must enforce next-event execution.

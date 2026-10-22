# Mentor notes

The owner's trading mentor is **Yakitori**. The setup in `docs/setup-spec.md` codifies
Yakitori's TTrades/ICT method. This file records what Yakitori has said and the real examples,
so detector decisions can be checked against them. Screenshots are in `docs/mentor-examples/`.

Recorded by the implementing agent from the owner's message of 2026-10-19. The owner's original
wording (Indonesian) is in the appendix. Lines marked *agent observation* are the agent's
reading of a screenshot, not something Yakitori said.

## Yakitori's answers

1. Bias: bullish on the **4H** timeframe.
2. TS (a wick sweep) stays valid, but **TBS** has the stronger probability.
3. The shift uses the **minor** swing.
4. Entry is at the **CISD line**.
5. Setups are taken in **all sessions**.
6. A setup does not always win; an entry is fine as long as there is a clear reason and clear
   evidence.

## Real examples

Files 1–3 are Yakitori's charts; files 4–6 are the continuation of those charts.

| File | Content |
|---|---|
| `1_yakitori_US30_5M_sebelum_entry.png` | US30 FOREX.com 5M, before entry |
| `2_yakitori_US30_5M_sesudah_entry.png` | US30 FOREX.com 5M, after entry (with 1H candles on the right) |
| `3_yakitori_XAUUSD_1H_rencana.png` | XAUUSD OANDA 1H, the trade plan |
| `4_lanjutan_US30_FXCM_5M_29Sep.png` | US30 FXCM 5M continuation, 2026-09-29 to 30 |
| `5_lanjutan_XAUUSD_OANDA_1H_25Sep-7Okt.png` | XAUUSD OANDA 1H, 2026-09-25 to 10-07 |
| `6_lanjutan_US30_FXCM_5M_lebar.png` | US30 FXCM 5M, wider view |

### US30, FOREX.com 5M, Tuesday 2026-09-29 (won about 3R)

- Sweep of SSL at about 51,405 (wick to about 51,385) around 15:00–15:30 WIB.
- Shift at about 51,448, from a swing high formed **after** the sweep.
- Entry at the CISD, 51,420.2. SL 51,385.3, later 51,388.3. TP at the BSL, 51,524.7.
- SL moved to break-even after "Break". Target reached around 18:00 WIB.
- The 1H candle of 15:00–16:00 WIB swept the previous 1H low and then expanded.
- *Agent observation (file 1):* the SSL line is labeled "Sellside Liquidity + Fair Value Gap",
  drawn from a low near 14:00 WIB; the "Ts" label sits under the 15:20 WIB candle; the "Shift"
  box starts after the sweep low.
- *Agent observation (file 2):* "CISD" is marked at about 51,420 near 16:05 WIB; two "Break"
  levels follow (about 16:00 and 17:25 WIB) before "BE"; the 1H candles are drawn on the right.

### XAUUSD, OANDA 1H, 2026-09-30 (plan; result open)

- Plan: entry 4,189.4, SL 4,183.2, TP 4,202.4 ("Eksternal Range Liq").
- The result cannot be determined from the 1H chart. Check it with 5M data for 15:00–21:00 WIB;
  the feed differs (HistData vs OANDA), so prices will not be identical.
- *Agent observation (file 3):* a "Ts" label near 09:00 WIB under a low of about 4,167.5, a
  "Break" level at about 4,186, and a drawn path "Shift" then "CISD" before the target. The
  shift level in this plan comes from a swing high that formed **before** the sweep low, which
  is why the shift rule uses the last confirmed minor swing high at each candle (spec R-H2).

### Validation log (detectors, 2026-10-20)

XAUUSD 2026-09-30, HistData 5M (`sia mentor-detect`, artifacts not committed). Yakitori's plan
levels are OANDA prices; HistData runs about 0.8–1.0 lower here.

| Item | Yakitori's plan (OANDA) | Detector (HistData) |
|---|---|---|
| Sweep low / SL | 4,183.2 | TBS of the SSL 4,182.845 at 17:45 WIB, sweep low 4,182.405 |
| CISD / entry | 4,189.4 | 4,188.445 |
| TP (external range) | 4,202.4 | nearest unswept 5M intermediate high 4,202.045 (15:35 WIB) |

In HistData that setup was **invalidated** at 18:05 WIB (close 4,180.055 below the sweep low)
before any shift. A deeper TS sweep followed (18:15 WIB, low 4,176.155, shift 18:40 WIB, CISD
4,179.945) with the same TP 4,202.045, which price reached at 19:30 WIB without first returning
to the entry. The 4H bias turned bullish at 16:00 WIB that day (it had been reset to neutral by
a data hole on 2026-09-28). Whether Yakitori's OANDA trade filled cannot be told from HistData.

In the backtest (problem period, configuration without 1H context) the 18:40 WIB order
was cancelled by rule a: the target 4,202.045 was touched at 19:30 WIB before the entry filled.
With the 1H context the setup was rejected (no context candle).

### Open questions for Yakitori (asked by the owner on 2026-10-20)

The backtester uses the owner's defaults until Yakitori answers (spec section 11, YQ-1 to YQ-5;
YQ-4 and YQ-5 added 2026-10-22).

1. Can the candle that sweeps the low also be the Shift candle? *Default: yes (2.8% of the
   setups that reach a shift, 2021-01 to 2025-02).*
2. After the sweep, if a later wick goes even lower but no candle closes below the sweep low,
   where does the SL go: under that lower wick, or under the original sweep low? *Default:
   under the lowest wick (19.7% of placed orders are affected, 2021-01 to 2025-02 without
   February–July 2023).*
3. While the buy limit at the CISD waits, which "new bearish CISD" cancels it? Price coming back
   down to the CISD line almost always closes below the open of the latest small up-move first.
   If that already counts, most pullback entries are cancelled before they fill. *Default since
   2026-10-20 (owner): rule c is off; the strict reading is run as a comparison.*
4. What kind of "Break" moves the SL to break-even? In the US30 example the BE came after two
   "Break" levels, far above the structure rule the backtest uses now (the first 5M close above
   the latest minor swing high after the fill). *Default: that structure rule; about 38% of the
   trades leave at break-even.*
5. Must the CISD close come after the Shift? Or may price close above the CISD line before the
   Shift, or on the Shift candle itself? *Default: the order is not required. In about a third
   of the cases the CISD close comes before the Shift, in about 42% on the same candle, and only
   in about a quarter after it.*

### Visual convention

In Yakitori's position tool the **green box is the SL zone** and the **grey box is the target
zone**, the reverse of TradingView's default colors.

## Appendix — the owner's original wording (Indonesian)

> Mentor saya bernama Yakitori. Jawaban Yakitori yang tercatat:
> 1. Bias: bullish di timeframe 4H.
> 2. Ts (wick) tetap valid, tapi TBS probabilitasnya lebih kuat.
> 3. Shift memakai swing minor.
> 4. Entry di garis CISD.
> 5. Setup diambil di semua sesi.
> 6. Setup tidak selalu menang; entry boleh selama ada alasan dan bukti yang jelas.
>
> - US30 FOREX.com 5M, Selasa 29 Sep 2026: sweep SSL ~51.405 (wick ~51.385) sekitar
>   15:00-15:30 WIB, Shift ~51.448 dari swing high SETELAH sweep, entry CISD 51.420,2,
>   SL 51.385,3 -> 51.388,3, TP BSL 51.524,7, SL ke BE setelah Break. Menang ~3R (target
>   ~18:00 WIB). Candle 1H 15:00-16:00 menyapu low 1H sebelumnya lalu ekspansi.
> - XAUUSD OANDA 1H, 30 Sep 2026: rencana entry 4.189,4, SL 4.183,2, TP 4.202,4. Hasil belum
>   bisa ditentukan dari 1H; cek dengan data 5M 15:00-21:00 WIB (beda feed, harga tidak identik).
> - Konvensi visual Yakitori: di position tool, kotak hijau = zona SL, kotak abu-abu = zona
>   target (dibalik dari default TradingView).

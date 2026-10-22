"""Detector samples for the mentor's review (spec R-Q4): seeded selection, 5M charts, template.

Samples come only from the in-sample period: the requested range may not reach the holdout,
setups in excluded or problem ranges are dropped, and the bars used for the charts are cut at
the holdout start before they are validated. The same seed, range and filters always give the
same rows. Charts are plain SVG (no plotting dependency); owner-facing text is Indonesian.
"""

from __future__ import annotations

import html
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from trading_agent.mentor.periods import EvaluationPeriods

WIB = "Asia/Jakarta"
BAR = pd.Timedelta(minutes=5)


@dataclass(frozen=True)
class SampleFilter:
    """Optional row filters on the detector export (``None`` = no filter)."""

    side: str | None = None
    sweep_type: str | None = None
    aligned: bool | None = None
    context_1h: bool | None = None
    reached_cisd: bool = False  # shift found and the CISD level confirmed by a close

    def mask(self, frame: pd.DataFrame) -> pd.Series:
        keep = pd.Series(True, index=frame.index)
        if self.side is not None:
            keep &= frame["side"] == self.side
        if self.sweep_type is not None:
            keep &= frame["sweep_type"] == self.sweep_type
        if self.aligned is not None:
            keep &= frame["aligned"].astype(bool) == self.aligned
        if self.context_1h is not None:
            keep &= frame["context_1h"].astype(bool) == self.context_1h
        if self.reached_cisd:
            keep &= (frame["shift_outcome"] == "shift") & frame["cisd_utc"].notna()
        return keep


@dataclass(frozen=True)
class Selection:
    rows: pd.DataFrame
    pool: int
    seed: int
    start: pd.Timestamp
    end: pd.Timestamp
    filters: SampleFilter


def select_samples(
    detections: pd.DataFrame,
    periods: EvaluationPeriods,
    *,
    seed: int,
    n: int,
    start: pd.Timestamp,
    end: pd.Timestamp,
    filters: SampleFilter | None = None,
) -> Selection:
    """``n`` rows drawn with ``seed`` from in-sample detections with penetration in
    ``[start, end)``, ordered by penetration time. Fails closed on any holdout overlap."""
    filters = filters or SampleFilter()
    if end > periods.holdout_start:
        raise PermissionError(
            f"Sample range ends {end} after the holdout start {periods.holdout_start}"
        )
    if not start < end or n < 1:
        raise ValueError("Need start < end and n >= 1")
    times = pd.to_datetime(detections["penetration_utc"], utc=True)
    in_range = (times >= start) & (times < end)
    in_sample = times.map(lambda t: periods.classify(t) == "in_sample").astype(bool)
    pool = detections[in_range & in_sample & filters.mask(detections)]
    if len(pool) < n:
        raise ValueError(f"Only {len(pool)} rows match; {n} requested")
    rows = pool.sample(n=n, random_state=seed)
    rows = rows.sort_values("penetration_utc", kind="stable").reset_index(names="source_row")
    rows.insert(0, "sample", range(1, n + 1))
    return Selection(rows, len(pool), seed, start, end, filters)


def pre_holdout_raw(raw: pd.DataFrame, periods: EvaluationPeriods) -> pd.DataFrame:
    """Raw 5M rows read before validation, cut one day after the holdout start so any source
    timezone offset is covered; ``pre_holdout`` makes the exact cut afterwards."""
    times = pd.to_datetime(raw["timestamp"], utc=True, format="mixed", errors="coerce")
    margin = periods.holdout_start + pd.Timedelta(days=1)
    return raw[times.isna() | (times < margin)].reset_index(drop=True)


def pre_holdout(bars: pd.DataFrame, periods: EvaluationPeriods) -> pd.DataFrame:
    """Validated bars (UTC ``timestamp``) strictly before the holdout start."""
    return bars[bars["timestamp"] < periods.holdout_start].reset_index(drop=True)


def _ts(value: Any) -> pd.Timestamp | None:
    return None if pd.isna(value) else pd.Timestamp(value).tz_convert("UTC")


def _wib(value: pd.Timestamp | None) -> str:
    return "-" if value is None else value.tz_convert(WIB).strftime("%Y-%m-%d %H:%M")


def render_chart(row: pd.Series, bars: pd.DataFrame) -> str:
    """SVG of the 5M candles around one detection (bars: UTC ``timestamp``, OHLC)."""
    stamps = pd.DatetimeIndex(bars["timestamp"])

    def at_open(value: pd.Timestamp) -> int:
        return int(stamps.searchsorted(value, side="right")) - 1

    def at_close(value: pd.Timestamp | None) -> int | None:
        return None if value is None else at_open(value - BAR)

    anchor, pen = _ts(row["level_anchor_utc"]), _ts(row["penetration_utc"])
    assert anchor is not None and pen is not None
    known, shift, cisd = _ts(row["sweep_known_utc"]), _ts(row["shift_utc"]), _ts(row["cisd_utc"])
    i_anchor, i_pen = at_open(anchor), at_open(pen)
    i_known, i_shift, i_cisd = at_close(known), at_close(shift), at_close(cisd)
    last = max(i for i in (i_pen, i_known, i_shift, i_cisd) if i is not None)
    lo, hi = max(i_anchor - 3, i_pen - 72, 0), min(last + 24, len(bars) - 1)
    window = bars.iloc[lo : hi + 1]
    level, extreme = float(row["level"]), float(row["sweep_extreme"])
    marks = [float(row[c]) for c in ("shift_level", "cisd_level") if pd.notna(row[c])]
    prices = [*window["low"], *window["high"], level, extreme, *marks]
    pmin, pmax = min(prices), max(prices)
    pad = (pmax - pmin) * 0.06 or 1.0
    pmin, pmax = pmin - pad, pmax + pad
    width, height, left, right, top, bottom = 1100, 540, 20, 170, 56, 64
    cw = (width - left - right) / len(window)

    def x(i: int) -> float:
        return left + (i - lo + 0.5) * cw

    def y(p: float) -> float:
        return float(top + (pmax - p) / (pmax - pmin) * (height - top - bottom))

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="Arial, sans-serif" font-size="12">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
    ]
    for k in range(7):
        p = pmin + k * (pmax - pmin) / 6
        out.append(f'<line x1="{left}" x2="{width - right}" y1="{y(p):.1f}" y2="{y(p):.1f}" '
                   f'stroke="#eee"/>')
        out.append(f'<text x="{width - right + 4}" y="{y(p) + 4:.1f}" fill="#999">{p:.2f}</text>')
    for i, color in ((i_pen, "#fde68a"), (i_known, "#fecaca")):
        if i is not None and lo <= i <= hi:
            out.append(f'<rect x="{x(i) - cw / 2:.1f}" y="{top}" width="{cw:.1f}" '
                       f'height="{height - top - bottom}" fill="{color}" opacity="0.7"/>')
    for i, (o, h, low, c) in enumerate(
        window[["open", "high", "low", "close"]].itertuples(index=False), start=lo
    ):
        color = "#16a34a" if c >= o else "#dc2626"
        out.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{y(h):.1f}" y2="{y(low):.1f}" '
                   f'stroke="{color}"/>')
        body_top, body_bottom = y(max(o, c)), y(min(o, c))
        out.append(f'<rect x="{x(i) - cw * 0.35:.1f}" y="{body_top:.1f}" '
                   f'width="{cw * 0.7:.1f}" height="{max(body_bottom - body_top, 0.8):.1f}" '
                   f'fill="{color}"/>')
    for i in range(lo, hi + 1, max(1, len(window) // 8)):
        label = stamps[i].tz_convert(WIB).strftime("%m-%d %H:%M")
        out.append(f'<text x="{x(i):.1f}" y="{height - bottom + 18}" text-anchor="middle" '
                   f'fill="#666">{label}</text>')
    out.append(f'<text x="{left}" y="{height - 14}" fill="#666">Waktu WIB; jeda antar-candle '
               f'dirapatkan. Kuning = candle penetrasi, merah = candle close-back (sweep '
               f'terkonfirmasi).</text>')

    def hline(p: float, start_index: int, color: str, label: str, dy: int, dash: str) -> None:
        x0 = x(max(start_index, lo))
        out.append(f'<line x1="{x0:.1f}" x2="{width - right}" y1="{y(p):.1f}" y2="{y(p):.1f}" '
                   f'stroke="{color}" stroke-width="1.6" stroke-dasharray="{dash}"/>')
        out.append(f'<text x="{width - right + 4}" y="{y(p) + dy:.1f}" fill="{color}" '
                   f'font-weight="bold">{html.escape(label)}</text>')

    liquidity = "SSL" if row["side"] == "long" else "BSL"
    hline(level, i_anchor, "#2563eb", f"{liquidity} {level:.2f}", -4, "6,4")
    hline(extreme, i_pen, "#9333ea", f"sweep {extreme:.2f}", 13, "2,3")
    if pd.notna(row["shift_level"]):
        hline(float(row["shift_level"]), i_pen, "#ea580c", f"Shift {row['shift_level']:.2f}",
              -4, "4,2")
    if pd.notna(row["cisd_level"]):
        hline(float(row["cisd_level"]), i_pen, "#0f766e", f"CISD {row['cisd_level']:.2f}", 13, "")
    for i, color, text, ty in (
        (i_shift, "#ea580c", "Shift", top + 12),
        (i_cisd, "#0f766e", "CISD close", top + 26),
    ):
        if i is not None and lo <= i <= hi:
            out.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{top}" y2="{height - bottom}" '
                       f'stroke="{color}" stroke-dasharray="3,3"/>')
            out.append(f'<text x="{x(i) + 3:.1f}" y="{ty}" fill="{color}" '
                       f'font-weight="bold">{text}</text>')
    if i_anchor < lo:
        out.append(f'<text x="{left + 4}" y="{y(level) - 6:.1f}" fill="#2563eb">level dari '
                   f'{_wib(anchor)} WIB (di kiri jendela)</text>')
    title = (
        f"#{row['sample']}  XAUUSD 5M  {str(row['side']).upper()}  {row['sweep_type']} of "
        f"{liquidity}  |  4H bias {row['bias_4h']} (searah: {bool(row['aligned'])})  |  "
        f"1H context: {bool(row['context_1h'])}  |  shift: {row['shift_outcome']}"
    )
    out.append(f'<text x="{left}" y="22" font-size="14" font-weight="bold">'
               f'{html.escape(title)}</text>')
    out.append(f'<text x="{left}" y="42" fill="#444">level {_wib(anchor)} · penetrasi '
               f'{_wib(pen)} · sweep {_wib(known)} · shift {_wib(shift)} · CISD close '
               f'{_wib(cisd)} (WIB, HistData bid)</text>')
    out.append("</svg>")
    return "\n".join(out)


def _describe(selection: Selection) -> str:
    active = {k: v for k, v in asdict(selection.filters).items() if v not in (None, False)}
    filters = ", ".join(f"{k}={v}" for k, v in active.items()) or "tanpa filter"
    return (
        f"penetrasi {selection.start:%Y-%m-%d} sampai sebelum {selection.end:%Y-%m-%d} (UTC), "
        f"hanya in-sample; filter: {filters}; {selection.pool:,} baris cocok; "
        f"seed {selection.seed}"
    )


def review_page(selection: Selection, charts: list[str], source: str) -> str:
    cards = "".join(
        f'<section><h2>Sampel {row["sample"]}</h2>{svg}<p class="q">Untuk Yakitori: apakah '
        f'{row["sweep_type"]} ini sah? Apakah Shift dan CISD ditandai di candle yang benar? '
        f"(valid / tidak valid / alasan)</p></section>"
        for (_, row), svg in zip(selection.rows.iterrows(), charts, strict=True)
    )
    return f"""<!doctype html><html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sampel Deteksi XAUUSD</title>
<style>body{{font-family:Arial,sans-serif;max-width:1150px;margin:0 auto;padding:16px;
background:#fff;color:#111}} svg{{width:100%;height:auto;border:1px solid #ddd}}
section{{margin:28px 0}} .q{{color:#444}}</style></head><body>
<h1>{len(selection.rows)} sampel deteksi, XAUUSD 5M (in-sample)</h1>
<p>Sumber: <code>{html.escape(source)}</code>; {html.escape(_describe(selection))}. Data HistData
bid; harga di broker Yakitori bisa berbeda sekitar 0,5 sampai 1,0. Untuk short, SSL/BSL dan
arah dibalik.</p>
{cards}</body></html>"""


def review_template(selection: Selection) -> str:
    """Markdown form for the mentor's verdict per sample and the setups the detector missed."""
    lines = [
        "# Review mentor: sampel deteksi XAUUSD 5M",
        "",
        f"Sampel: {_describe(selection)}.",
        "",
        "Diisi oleh: ______  Tanggal review: ______",
        "",
        "## 1. Penilaian per sampel (precision)",
        "",
        "Isi *Penilaian* dengan `valid` atau `tidak valid`. Kalau tidak valid, tulis bagian mana "
        "yang salah (sweep, Shift, CISD, bias 4H, konteks 1H) dan alasannya.",
        "",
        "| # | Arah | Tipe | Penetrasi (WIB) | Shift | Penilaian | Bagian yang salah | Alasan |",
        "|---:|---|---|---|---|---|---|---|",
    ]
    for _, row in selection.rows.iterrows():
        pen = _ts(row["penetration_utc"])
        lines.append(
            f"| {row['sample']} | {row['side']} | {row['sweep_type']} | {_wib(pen)} | "
            f"{row['shift_outcome']} |  |  |  |"
        )
    lines += [
        "",
        "## 2. Setup yang ditunjuk mentor sendiri (recall)",
        "",
        "Untuk mengukur recall, mentor memeriksa satu rentang waktu penuh dan menunjuk semua "
        "setup yang menurutnya ada. Rentang itu harus sebelum 2025-02-12 (holdout tertutup).",
        "",
        "Rentang yang diperiksa (WIB): dari ______ sampai ______",
        "",
        "| # | Tanggal (WIB) | Jam sweep (WIB) | Arah (long/short) | Level SSL/BSL kira-kira "
        "| TS/TBS | Jam Shift | Level CISD | Catatan |",
        "|---:|---|---|---|---|---|---|---|---|",
        "| 1 |  |  |  |  |  |  |  |  |",
        "| 2 |  |  |  |  |  |  |  |  |",
        "| 3 |  |  |  |  |  |  |  |  |",
        "",
        "Setiap setup di bagian 2 dicocokkan dengan ekspor detektor penuh untuk rentang yang "
        "sama (bukan hanya dengan sampel ini); yang tidak ada di ekspor dihitung tidak "
        "terdeteksi.",
        "",
    ]
    return "\n".join(lines)


def write_review_set(
    selection: Selection,
    bars: pd.DataFrame,
    output_dir: Path,
    identity: dict[str, Any],
    source: str,
    render: Callable[[pd.Series, pd.DataFrame], str] = render_chart,
) -> Path:
    """Write charts, page, template, rows and metadata into a new directory."""
    output_dir.mkdir(parents=True, exist_ok=False)
    charts = []
    for _, row in selection.rows.iterrows():
        svg = render(row, bars)
        (output_dir / f"sample_{int(row['sample']):02d}.svg").write_text(svg, encoding="utf-8")
        charts.append(svg)
    selection.rows.to_csv(output_dir / "samples.csv", index=False)
    (output_dir / "index.html").write_text(
        review_page(selection, charts, source), encoding="utf-8"
    )
    (output_dir / "review_template.md").write_text(review_template(selection), encoding="utf-8")
    meta = {
        **identity,
        "seed": selection.seed,
        "n": len(selection.rows),
        "start": selection.start.isoformat(),
        "end": selection.end.isoformat(),
        "filters": asdict(selection.filters),
        "pool": selection.pool,
        "source_rows": [int(v) for v in selection.rows["source_row"]],
    }
    (output_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return output_dir

"""HistData.com ASCII M1 bars -> validated UTC 5M CSV (spec R-D1b, R-D1c).

Line format: ``YYYYMMDD HHMMSS;open;high;low;close;volume`` (bid prices, volume always 0).

Clock (PROVISIONAL, verified from the data on 2026-10-19): raw timestamps are London wall time
minus five hours, i.e. UTC-5 while Europe/London is on GMT and UTC-4 while it is on BST. Three
independent signals agree: the daily break and Sunday open sit at raw 17:00/18:00 all year,
except in the weeks when US and EU daylight saving disagree, when they shift one hour earlier;
and US payroll volatility (08:30 New York) appears at raw 08:30 in summer and in winter, but at
07:30 in the late-October/early-November mismatch week. A fixed UTC-5 clock contradicts all
three, despite the source's own description.

Re-sent minutes (PROVISIONAL): since late June 2026 the files contain minutes sent again, out
of order and with different values. Which copy is right cannot be known, so every row of a
conflicting minute is dropped and the whole 5M slot containing it is excluded: no 5M bar is
built from doubtful data, and the hole is reported as an unexpected gap (so the 1H/4H candles
around it are incomplete and never signal). Distinct rows that are merely out of order are
sorted and counted. Exact duplicates are left to the loader, which removes and reports them.
For every excluded slot the lowest and highest price that any version of its minutes reached
is written to ``<output>.uncertain.csv`` (R-D1f); detectors use these bounds only to decide
whether a liquidity level certainly survived the hole.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from trading_agent.market_data.calendars import MarketCalendar
from trading_agent.mentor.data.loader import (
    BAR,
    BAR_FREQ,
    PRICE_COLUMNS,
    DataLoadError,
    LoadReport,
    ValidatedBars,
    validate_bars,
)

CLOCK_ZONE = "Europe/London"
CLOCK_SHIFT = pd.Timedelta(5, unit="h")
CLOCK_DESCRIPTION = "Europe/London wall time minus 5 hours"
M1 = pd.Timedelta(1, unit="min")
_COLUMNS = ("timestamp", *PRICE_COLUMNS, "volume")


def histdata_clock_to_utc(raw: pd.Series) -> pd.Series:
    """Convert naive HistData clock times to UTC (see the module docstring)."""
    shifted = raw + CLOCK_SHIFT
    try:
        local = shifted.dt.tz_localize(CLOCK_ZONE, ambiguous="raise", nonexistent="raise")
    # pandas raises pytz.InvalidTimeError subclasses (not ValueError) and does not re-export
    # them; the affected raw hours fall on Saturday evenings, when the market is closed.
    except Exception as exc:
        raise DataLoadError(f"HistData time is ambiguous in {CLOCK_DESCRIPTION}: {exc}") from exc
    utc: pd.Series = local.dt.tz_convert("UTC")
    return utc


def _source_text(path: Path) -> str:
    if path.suffix.lower() != ".zip":
        return path.read_text(encoding="utf-8")
    with zipfile.ZipFile(path) as archive:
        members = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if len(members) != 1:
            raise DataLoadError(f"{path.name} must contain exactly one CSV member")
        return archive.read(members[0]).decode("utf-8")


def read_histdata_m1(paths: Sequence[Path]) -> pd.DataFrame:
    """Parse HistData files (``.zip`` or ``.csv``) into M1 bars with UTC open times."""
    frames = []
    for path in paths:
        raw = pd.read_csv(
            io.StringIO(_source_text(path)), sep=";", header=None, dtype=str,
            keep_default_na=False,
        )
        if raw.shape[1] != len(_COLUMNS):
            raise DataLoadError(f"{path.name}: expected 6 fields per line, found {raw.shape[1]}")
        raw.columns = list(_COLUMNS)
        frames.append(raw)
    combined = pd.concat(frames, ignore_index=True)
    try:
        naive = pd.to_datetime(combined["timestamp"].str.strip(), format="%Y%m%d %H%M%S")
    except ValueError as exc:
        raise DataLoadError(f"Unparseable HistData timestamp: {exc}") from exc
    combined["timestamp"] = histdata_clock_to_utc(naive)
    return combined


def drop_conflicting_minutes(
    frame: pd.DataFrame,
) -> tuple[pd.DataFrame, tuple[pd.Timestamp, ...], int]:
    """Drop every row of a minute that appears with different values; sort the rest.

    Returns the cleaned frame (stable-sorted by time), the dropped minutes and the number of
    remaining rows that were earlier than their predecessor in file order.
    """
    values = frame.drop_duplicates()
    conflicting = values["timestamp"][values["timestamp"].duplicated()].drop_duplicates()
    cleaned = frame[~frame["timestamp"].isin(conflicting)].reset_index(drop=True)
    reordered = int((cleaned["timestamp"].diff() < pd.Timedelta(0)).sum())
    cleaned = cleaned.sort_values("timestamp", kind="stable").reset_index(drop=True)
    dropped = tuple(sorted(pd.Timestamp(ts) for ts in conflicting))
    return cleaned, dropped, reordered


def slot_bounds(
    raw: pd.DataFrame, excluded_slots: tuple[pd.Timestamp, ...]
) -> pd.DataFrame:
    """Lowest low and highest high over every row (all versions) inside each excluded slot."""
    if not excluded_slots:
        return pd.DataFrame(columns=["slot", "possible_low", "possible_high"])
    slot = raw["timestamp"].dt.floor(BAR_FREQ)
    inside = raw[slot.isin(list(excluded_slots))].assign(
        slot=slot,
        low=lambda f: pd.to_numeric(f["low"], errors="raise"),
        high=lambda f: pd.to_numeric(f["high"], errors="raise"),
    )
    bounds: pd.DataFrame = (
        inside.groupby("slot", sort=True)
        .agg(possible_low=("low", "min"), possible_high=("high", "max"))
        .reset_index()
    )
    return bounds


def validate_histdata_m1(frame: pd.DataFrame, calendar: MarketCalendar) -> ValidatedBars:
    """Apply the loader's validation (R-D5, R-D5a) to M1 bars whose times are already UTC."""
    return validate_bars(frame, bar=M1, source_timezone="UTC", calendar=calendar, source="histdata")


def aggregate_to_5m(
    m1: ValidatedBars, excluded_slots: tuple[pd.Timestamp, ...] = ()
) -> tuple[pd.DataFrame, int]:
    """5M bars labeled by open time from the M1 bars inside them; empty slots stay absent.

    Slots in ``excluded_slots`` are not built at all. Returns the frame (with an ``m1_bars``
    count column) and the number of 5M bars built from fewer than five M1 bars (minutes
    without quotes are absent in the source).
    """
    if m1.bar != M1:
        raise ValueError("aggregate_to_5m expects 1-minute bars")
    frame = m1.frame
    frame = frame[~frame["timestamp"].dt.floor(BAR).isin(list(excluded_slots))]
    five = (
        frame.assign(slot=frame["timestamp"].dt.floor(BAR))
        .groupby("slot", sort=True)
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
            m1_bars=("open", "size"),
        )
        .reset_index()
        .rename(columns={"slot": "timestamp"})
    )
    return five, int((five["m1_bars"] < 5).sum())


@dataclass(frozen=True)
class HistDataConversion:
    output: Path
    m1_report: LoadReport
    bars_5m: int
    partial_5m_bars: int
    conflicting_minutes: tuple[pd.Timestamp, ...]
    excluded_5m_slots: tuple[pd.Timestamp, ...]
    reordered_rows: int


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def convert_histdata(
    paths: Sequence[Path], output: Path, calendar: MarketCalendar
) -> HistDataConversion:
    """Validate HistData M1 files and write a UTC 5M CSV plus a provenance manifest.

    Never overwrites: both the CSV and ``<output>.manifest.json`` must not exist yet.
    """
    manifest_path = output.with_suffix(".manifest.json")
    uncertain_path = output.with_suffix(".uncertain.csv")
    for target in (output, manifest_path, uncertain_path):
        if target.exists():
            raise FileExistsError(f"{target} exists; derived data is never overwritten")
    raw = read_histdata_m1(paths)
    cleaned, conflicting, reordered = drop_conflicting_minutes(raw)
    m1 = validate_histdata_m1(cleaned, calendar)
    excluded: tuple[pd.Timestamp, ...] = ()
    if conflicting:
        slots = pd.Series(list(conflicting)).dt.floor(BAR_FREQ).drop_duplicates().sort_values()
        excluded = tuple(pd.Timestamp(ts) for ts in slots)
    five, partial = aggregate_to_5m(m1, excluded)
    rendered = five.assign(timestamp=five["timestamp"].map(lambda ts: ts.isoformat()))
    with output.open("x", encoding="utf-8", newline="") as handle:
        rendered.to_csv(handle, index=False)
    bounds = slot_bounds(raw, excluded)
    with uncertain_path.open("x", encoding="utf-8", newline="") as handle:
        bounds.assign(slot=bounds["slot"].map(lambda ts: ts.isoformat())).to_csv(
            handle, index=False
        )
    report = m1.report
    manifest = {
        "source": "HistData.com ASCII M1, bid",
        "clock": CLOCK_DESCRIPTION,
        "sources": [{"file": p.name, "sha256": _sha256(p)} for p in paths],
        "calendar": report.calendar,
        "m1_rows_read": report.rows_read,
        "m1_rows_loaded": report.rows_loaded,
        "m1_exact_duplicates_removed": len(report.exact_duplicates_removed),
        "m1_closed_session_flat_bars_dropped": report.closed_session_flat_bars_dropped,
        "m1_conflicting_minutes_dropped": len(conflicting),
        "m1_rows_reordered": reordered,
        "excluded_5m_slots": [ts.isoformat() for ts in excluded],
        "excluded_slot_bounds": uncertain_path.name,
        "m1_first_open_utc": report.first_open.isoformat(),
        "m1_last_open_utc": report.last_open.isoformat(),
        "bars_5m": len(five),
        "partial_5m_bars": partial,
    }
    with manifest_path.open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
    return HistDataConversion(output, report, len(five), partial, conflicting, excluded, reordered)


def read_slot_bounds(path: Path) -> pd.DataFrame:
    """Read ``<output>.uncertain.csv`` written by :func:`convert_histdata`."""
    frame = pd.read_csv(path)
    frame["slot"] = pd.to_datetime(frame["slot"], utc=True)
    return frame

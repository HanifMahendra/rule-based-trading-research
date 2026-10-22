"""Evaluation of the mentor's filled review and recall forms (spec R-Q4, format
``mentor-evaluation/1``).

Precision: the mentor's verdict per detector sample. Recall: every setup the mentor marked in
the recall week is matched with the full detector export of that week by the rule fixed before
any answer (same side, penetration candle within ``MATCH_TOLERANCE`` of the mentor's sweep
time). The mentor's own CISD/Shift order uses the YQ-5 definition. Only counts and proportions
are computed: no trade outcome, R or expectancy. Forms are parsed strictly; anything that does
not fit the fixed columns or allowed values fails with the row named.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from trading_agent.mentor.periods import EvaluationPeriods
from trading_agent.mentor.review import (
    MATCH_TOLERANCE,
    RECALL_COLUMNS,
    REVIEW_COLUMNS,
    WIB,
    load_recall_week,
)

FORMAT = "mentor-evaluation/1"
VERDICTS = {"valid": "valid", "tidak valid": "invalid", "": "unanswered"}
PARTS = {  # keyword in "Bagian yang salah" -> part
    "sweep": "sweep", "shift": "shift", "cisd": "cisd", "bias": "bias_4h", "4h": "bias_4h",
    "konteks": "context_1h", "context": "context_1h", "1h": "context_1h",
}
ORDERS = ("before", "same", "after", "unknown")


class FormError(ValueError):
    """A filled form does not match its fixed columns or allowed values."""


def read_table(text: str, columns: tuple[str, ...]) -> list[dict[str, str]]:
    """Rows of the Markdown table whose header cells equal ``columns`` exactly."""
    lines = text.splitlines()
    header = "| " + " | ".join(columns) + " |"
    starts = [i for i, line in enumerate(lines) if line.strip() == header]
    if len(starts) != 1:
        raise FormError(f"Expected one table with header {header!r}, found {len(starts)}")
    rows = []
    for line in lines[starts[0] + 2:]:
        if not line.strip().startswith("|"):
            break
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != len(columns):
            raise FormError(f"Row {line!r} has {len(cells)} cells, expected {len(columns)}")
        rows.append(dict(zip(columns, cells, strict=True)))
    return rows


def wilson(successes: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    """Wilson score 95% interval of a proportion; ``None`` without observations."""
    if n == 0:
        return None
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def _proportion(successes: int, n: int) -> dict[str, Any]:
    interval = wilson(successes, n)
    return {"value": successes / n if n else None,
            "ci95": list(interval) if interval else None}


def _parts(text: str) -> list[str]:
    lowered = text.lower()
    found = sorted({part for key, part in PARTS.items() if key in lowered})
    return found or (["other"] if lowered else [])


def evaluate_review(set_dir: Path, form: str) -> dict[str, Any]:
    """Precision of one sample set from its filled ``review_template.md``."""
    samples = pd.read_csv(set_dir / "samples.csv")
    meta = json.loads((set_dir / "meta.json").read_text(encoding="utf-8"))
    rows = read_table(form, REVIEW_COLUMNS)
    if [r["#"] for r in rows] != [str(s) for s in samples["sample"]]:
        raise FormError(f"Form rows do not match {set_dir / 'samples.csv'}")
    results: list[dict[str, Any]] = []
    parts_count: dict[str, int] = {}
    for row, (_, sample) in zip(rows, samples.iterrows(), strict=True):
        if (row["Arah"], row["Tipe"]) != (sample["side"], sample["sweep_type"]):
            raise FormError(f"Sample {row['#']}: side or type differs from samples.csv")
        verdict = row["Penilaian"].lower()
        if verdict not in VERDICTS:
            raise FormError(f"Sample {row['#']}: Penilaian {row['Penilaian']!r} is not "
                            f"'valid', 'tidak valid' or empty")
        parts = _parts(row["Bagian yang salah"]) if VERDICTS[verdict] == "invalid" else []
        for part in parts:
            parts_count[part] = parts_count.get(part, 0) + 1
        results.append({
            "sample": int(sample["sample"]), "side": sample["side"],
            "sweep_type": sample["sweep_type"], "penetration_utc": sample["penetration_utc"],
            "verdict": VERDICTS[verdict], "wrong_parts": parts, "reason": row["Alasan"],
        })
    valid = sum(r["verdict"] == "valid" for r in results)
    invalid = sum(r["verdict"] == "invalid" for r in results)
    return {
        "set": set_dir.name, "seed": meta.get("seed"), "filters": meta.get("filters"),
        "n": len(results), "valid": valid, "invalid": invalid,
        "unanswered": len(results) - valid - invalid,
        "precision": _proportion(valid, valid + invalid),
        "wrong_parts": dict(sorted(parts_count.items())), "samples": results,
    }


@dataclass(frozen=True)
class MarkedSetup:
    row: int
    sweep: pd.Timestamp  # UTC open time of the mentor's sweep candle
    side: str
    sweep_type: str
    shift: pd.Timestamp | None
    cisd: pd.Timestamp | None
    entry: str
    note: str


def _clock(date: str, clock: str, row: int, column: str) -> pd.Timestamp:
    try:
        local = pd.Timestamp(f"{date} {clock}").tz_localize(WIB)
    except (ValueError, TypeError) as error:
        raise FormError(f"Recall row {row}: {column} {clock!r} is not HH:MM") from error
    if local.minute % 5 or local.second:
        raise FormError(f"Recall row {row}: {column} {clock} is not a 5M candle open time")
    return local.tz_convert("UTC")


def parse_recall(form: str, start: pd.Timestamp, end: pd.Timestamp) -> list[MarkedSetup]:
    """Filled rows of the recall form; empty rows are skipped.

    Shift and CISD times are on the sweep's WIB date; a time earlier than the sweep candle is
    taken as the next day (a setup across midnight)."""
    marked = []
    for row in read_table(form, RECALL_COLUMNS):
        number = int(row["#"])
        if not any(value for key, value in row.items() if key != "#"):
            continue
        date, side = row["Tanggal (WIB)"], row["Arah (long/short)"].lower()
        if side not in ("long", "short"):
            raise FormError(f"Recall row {number}: Arah must be 'long' or 'short'")
        sweep_type = row["TS/TBS"].upper()
        if sweep_type not in ("TS", "TBS", ""):
            raise FormError(f"Recall row {number}: TS/TBS must be 'TS', 'TBS' or empty")
        entry = row["Akan entry? (ya/tidak)"].lower()
        if entry not in ("ya", "tidak", ""):
            raise FormError(f"Recall row {number}: Akan entry must be 'ya', 'tidak' or empty")
        sweep = _clock(date, row["Jam candle sweep (WIB)"], number, "Jam candle sweep")
        if not start <= sweep < end:
            raise FormError(f"Recall row {number}: sweep {sweep} is outside the recall week")
        shift = _after(sweep, date, row, number, "Jam Shift (WIB)")
        cisd = _after(sweep, date, row, number, "Jam CISD close (WIB)")
        marked.append(MarkedSetup(number, sweep, side, sweep_type, shift, cisd, entry,
                                  row["Catatan"]))
    return marked


def _after(
    sweep: pd.Timestamp, date: str, row: dict[str, str], number: int, column: str
) -> pd.Timestamp | None:
    """A time on the sweep's WIB date; earlier than the sweep candle means the next day."""
    if not row[column]:
        return None
    instant = _clock(date, row[column], number, column)
    return instant + pd.Timedelta(1, unit="D") if instant < sweep else instant


def order(shift: pd.Timestamp | None, cisd: pd.Timestamp | None) -> str:
    """YQ-5 definition: the CISD close candle before, on or after the Shift candle."""
    if shift is None or cisd is None:
        return "unknown"
    return "before" if cisd < shift else "same" if cisd == shift else "after"


def evaluate_recall(
    week_dir: Path, form: str, detections: pd.DataFrame, periods: EvaluationPeriods
) -> dict[str, Any]:
    week = load_recall_week(week_dir)
    if week.end > periods.holdout_start:
        raise PermissionError("The recall week reaches the holdout")
    times = pd.to_datetime(detections["penetration_utc"], utc=True)
    inside = detections[(times >= week.start) & (times < week.end)].copy()
    if inside.empty:
        raise FormError("The detector export has no sweep in the recall week")
    inside["pen"] = times[inside.index]
    marked = parse_recall(form, week.start, week.end)
    setups, entry = [], {key: {"marked": 0, "detected": 0} for key in ("ya", "tidak", "")}
    orders = dict.fromkeys(ORDERS, 0)
    for item in marked:
        same_side = inside[inside["side"] == item.side]
        distance = (same_side["pen"] - item.sweep).abs()
        close = same_side[distance <= MATCH_TOLERANCE]
        match: dict[str, Any] | None = None
        if len(close):
            best = close.loc[distance[close.index].idxmin()]
            match = {key: (None if pd.isna(best[key]) else str(best[key])) for key in (
                "penetration_utc", "sweep_type", "shift_outcome", "shift_utc", "cisd_utc")}
            match["aligned"] = bool(best["aligned"])
            match["context_1h"] = bool(best["context_1h"])
        sequence = order(item.shift, item.cisd)
        orders[sequence] += 1
        entry[item.entry]["marked"] += 1
        entry[item.entry]["detected"] += match is not None
        setups.append({**asdict(item), "sweep": item.sweep.isoformat(),
                       "shift": None if item.shift is None else item.shift.isoformat(),
                       "cisd": None if item.cisd is None else item.cisd.isoformat(),
                       "detected": match is not None, "match": match, "order": sequence})
    reached = inside[(inside["shift_outcome"] == "shift") & inside["cisd_utc"].notna()
                     & inside["aligned"].astype(bool)]
    unmarked = sum(
        not any(m.side == side and abs(m.sweep - pen) <= MATCH_TOLERANCE for m in marked)
        for side, pen in zip(reached["side"], reached["pen"], strict=True)
    )
    detected = sum(s["detected"] for s in setups)
    return {
        "week": week.describe(),
        "tolerance_minutes": int(MATCH_TOLERANCE.total_seconds() // 60),
        "marked": len(marked), "detected": detected,
        "recall": _proportion(detected, len(marked)),
        "by_entry": entry,
        "detector_setups_in_week": len(reached),
        "detector_setups_not_marked": unmarked,
        "cisd_shift_order": orders,
        "setups": setups,
    }


def _pct(proportion: dict[str, Any]) -> str:
    if proportion["value"] is None:
        return "-"
    low, high = proportion["ci95"]
    return f"{proportion['value']:.1%} [{low:.1%}, {high:.1%}]"


def render_markdown(report: dict[str, Any]) -> str:
    lines = [f"# Evaluasi jawaban mentor ({report['format']})", "",
             "Hanya hitungan dan proporsi; tidak ada outcome, R atau expectancy.", ""]
    for review in report["precision"]:
        lines += [
            f"## Precision: {review['set']} (seed {review['seed']})", "",
            f"- Sampel {review['n']}: valid {review['valid']}, tidak valid {review['invalid']}, "
            f"belum dijawab {review['unanswered']}",
            f"- Precision (valid / dijawab), Wilson 95%: {_pct(review['precision'])}",
            f"- Bagian yang salah: {review['wrong_parts'] or '-'}", "",
        ]
    recall = report["recall"]
    if recall is not None:
        orders = recall["cisd_shift_order"]
        lines += [
            f"## Recall: minggu {recall['week']['start'][:10]} (seed {recall['week']['seed']})",
            "",
            f"- Setup mentor {recall['marked']}, terdeteksi {recall['detected']} "
            f"(±{recall['tolerance_minutes']} menit, arah sama)",
            f"- Recall, Wilson 95%: {_pct(recall['recall'])}",
            f"- Per 'akan entry': {recall['by_entry']}",
            f"- Setup detektor (searah bias, Shift dan CISD) di minggu ini: "
            f"{recall['detector_setups_in_week']}, tidak ditandai mentor: "
            f"{recall['detector_setups_not_marked']}",
            f"- Urutan CISD vs Shift dari tanda mentor (definisi YQ-5): sebelum "
            f"{orders['before']}, candle sama {orders['same']}, sesudah {orders['after']}, "
            f"tidak lengkap {orders['unknown']}", "",
        ]
    return "\n".join(lines)


def write_evaluation(report: dict[str, Any], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / "evaluation.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    (output_dir / "evaluation.md").write_text(render_markdown(report), encoding="utf-8")
    return output_dir

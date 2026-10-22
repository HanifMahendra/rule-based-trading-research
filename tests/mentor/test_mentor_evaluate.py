from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from conftest import open_session_bars
from test_mentor_review import END, PERIODS, START, _recall_bars, detections

from trading_agent.cli import main
from trading_agent.mentor.evaluate import (
    FORMAT,
    FormError,
    evaluate_recall,
    evaluate_review,
    order,
    parse_recall,
    wilson,
)
from trading_agent.mentor.review import (
    RecallWeek,
    select_samples,
    write_recall_week,
    write_review_set,
)

UTC = "UTC"
WEEK = RecallWeek(pd.Timestamp("2024-01-07", tz=UTC), pd.Timestamp("2024-01-13", tz=UTC), 9, 3)


def _fill(form: str, answers: dict[int, list[str]]) -> str:
    """Write ``answers`` into the cells after the prefilled ones of each numbered row."""
    lines = form.splitlines()
    for i, line in enumerate(lines):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| ") and cells[0].isdigit() and int(cells[0]) in answers:
            filled = answers[int(cells[0])]
            cells = cells[: len(cells) - len(filled)] + filled
            lines[i] = "| " + " | ".join(cells) + " |"
    return "\n".join(lines) + "\n"


def _review_set(tmp_path: Path) -> Path:
    selection = select_samples(detections(), PERIODS, seed=5, n=6, start=START, end=END)
    bars = open_session_bars("2024-01-08", "2024-01-14")
    return write_review_set(selection, bars, tmp_path / "set", {}, "detections.csv")


def _recall_detections() -> pd.DataFrame:
    def row(side: str, pen: str, aligned: bool, reached: bool) -> dict[str, object]:
        return {"side": side, "sweep_type": "TBS", "penetration_utc": pen,
                "shift_outcome": "shift" if reached else "invalidated",
                "shift_utc": pen if reached else None, "cisd_utc": pen if reached else None,
                "aligned": aligned, "context_1h": True}

    return pd.DataFrame([
        row("long", "2024-01-09T03:00:00+00:00", True, True),
        row("short", "2024-01-10T05:00:00+00:00", True, True),
        row("long", "2024-01-11T07:00:00+00:00", False, False),
        row("long", "2024-01-20T07:00:00+00:00", True, True),  # outside the week
    ])


RECALL_ANSWERS = {  # Tanggal, sweep, arah, level, TS/TBS, Shift, CISD close, level, entry, note
    1: ["2024-01-09", "10:10", "long", "2000", "TBS", "10:30", "10:20", "2001", "ya", ""],
    2: ["2024-01-10", "12:20", "short", "2010", "TS", "12:40", "12:40", "2009", "tidak", ""],
    3: ["2024-01-11", "23:55", "long", "1990", "", "00:10", "00:20", "", "", "lewat tengah malam"],
    4: ["2024-01-11", "14:05", "long", "1995", "TBS", "", "", "", "", ""],
}


def _recall_form(answers: dict[int, list[str]] = RECALL_ANSWERS) -> str:
    from trading_agent.mentor.review import recall_template

    return _fill(recall_template(WEEK), answers)


def test_wilson_and_order() -> None:
    low, high = wilson(3, 4)  # type: ignore[misc]
    assert round(low, 4) == 0.3006 and round(high, 4) == 0.9544
    assert wilson(0, 0) is None
    t = pd.Timestamp("2024-01-09 03:00", tz=UTC)
    assert order(t, t - pd.Timedelta(5, unit="min")) == "before"
    assert order(t, t) == "same" and order(t, t + pd.Timedelta(5, unit="min")) == "after"
    assert order(None, t) == "unknown"


def test_precision_from_a_synthetic_form(tmp_path: Path) -> None:
    out = _review_set(tmp_path)
    form = _fill((out / "review_template.md").read_text(encoding="utf-8"), {
        1: ["valid", "", ""], 2: ["Valid", "", ""], 3: ["valid", "", ""],
        4: ["tidak valid", "Shift dan CISD", "shift terlalu awal"],
    })
    result = evaluate_review(out, form)
    assert (result["n"], result["valid"], result["invalid"], result["unanswered"]) == (6, 3, 1, 2)
    assert result["precision"]["value"] == 0.75
    assert [round(v, 4) for v in result["precision"]["ci95"]] == [0.3006, 0.9544]
    assert result["wrong_parts"] == {"cisd": 1, "shift": 1}
    assert result["samples"][3]["reason"] == "shift terlalu awal"


def test_review_form_errors(tmp_path: Path) -> None:
    out = _review_set(tmp_path)
    form = (out / "review_template.md").read_text(encoding="utf-8")
    with pytest.raises(FormError, match="Penilaian"):
        evaluate_review(out, _fill(form, {1: ["mungkin", "", ""]}))
    other = form.replace("| 1 | ", "| 9 | ", 1)
    with pytest.raises(FormError, match="do not match"):
        evaluate_review(out, other)
    with pytest.raises(FormError, match="one table"):
        evaluate_review(out, "no table here")


def test_recall_from_a_synthetic_form(tmp_path: Path) -> None:
    week_dir = write_recall_week(WEEK, _recall_bars(), tmp_path / "week", {})
    result = evaluate_recall(week_dir, _recall_form(), _recall_detections(), PERIODS)
    assert (result["marked"], result["detected"]) == (4, 2)
    assert [s["detected"] for s in result["setups"]] == [True, False, False, True]
    assert result["setups"][0]["match"]["penetration_utc"] == "2024-01-09T03:00:00+00:00"
    assert result["recall"]["value"] == 0.5
    assert result["by_entry"] == {"ya": {"marked": 1, "detected": 1},
                                  "tidak": {"marked": 1, "detected": 0},
                                  "": {"marked": 2, "detected": 1}}
    assert result["detector_setups_in_week"] == 2
    assert result["detector_setups_not_marked"] == 1  # the short 20 minutes away
    assert result["cisd_shift_order"] == {"before": 1, "same": 1, "after": 1, "unknown": 1}
    assert result["setups"][2]["shift"] == "2024-01-11T17:10:00+00:00"  # next WIB day


def test_recall_form_errors(tmp_path: Path) -> None:
    start, end = WEEK.start, WEEK.end
    with pytest.raises(FormError, match="outside the recall week"):
        parse_recall(_recall_form({1: ["2024-01-15", "10:10", "long"] + [""] * 7}), start, end)
    with pytest.raises(FormError, match="5M candle"):
        parse_recall(_recall_form({1: ["2024-01-09", "10:12", "long"] + [""] * 7}), start, end)
    with pytest.raises(FormError, match="Arah"):
        parse_recall(_recall_form({1: ["2024-01-09", "10:10", "naik"] + [""] * 7}), start, end)
    assert parse_recall(_recall_form({}), start, end) == []
    late = RecallWeek(pd.Timestamp("2024-01-14", tz=UTC), pd.Timestamp("2024-01-20", tz=UTC), 1, 1)
    week_dir = tmp_path / "late"
    week_dir.mkdir()
    (week_dir / "meta.json").write_text(json.dumps(late.describe()), encoding="utf-8")
    with pytest.raises(PermissionError, match="holdout"):
        evaluate_recall(week_dir, _recall_form(), _recall_detections(), PERIODS)


def test_cli_writes_the_fixed_format(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                     capsys: pytest.CaptureFixture[str]) -> None:
    from test_mentor_review import CONFIG

    out = _review_set(tmp_path)
    review = tmp_path / "review_filled.md"
    review.write_text(_fill((out / "review_template.md").read_text(encoding="utf-8"),
                            {1: ["valid", "", ""]}), encoding="utf-8")
    week_dir = write_recall_week(WEEK, _recall_bars(), tmp_path / "week", {})
    recall = tmp_path / "recall_filled.md"
    recall.write_text(_recall_form(), encoding="utf-8")
    found = tmp_path / "detections.csv"
    _recall_detections().to_csv(found, index=False)
    config = tmp_path / "periods.toml"
    config.write_text(CONFIG, encoding="utf-8")
    argv = ["sia", "mentor-evaluate", "--review", str(out), str(review),
            "--recall", str(week_dir), str(recall), "--detections", str(found),
            "--config", str(config), "--output-dir", str(tmp_path / "eval")]
    monkeypatch.setattr("sys.argv", argv)
    main()
    assert json.loads(capsys.readouterr().out)["format"] == FORMAT
    report = json.loads((tmp_path / "eval" / "evaluation.json").read_text(encoding="utf-8"))
    assert sorted(report) == ["format", "inputs", "precision", "recall"]
    assert report["precision"][0]["valid"] == 1 and report["recall"]["detected"] == 2
    text = (tmp_path / "eval" / "evaluation.json").read_text(encoding="utf-8").lower()
    assert not any(word in text for word in ("net_r", "gross_r", "expectancy", "pnl"))
    assert "Recall, Wilson 95%: 50.0%" in (tmp_path / "eval" / "evaluation.md").read_text(
        encoding="utf-8")
    with pytest.raises(FileExistsError):
        main()

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from conftest import open_session_bars, write_csv

from trading_agent.cli import main
from trading_agent.mentor.periods import EvaluationPeriods, ExcludedRange
from trading_agent.mentor.review import (
    SampleFilter,
    pre_holdout,
    pre_holdout_raw,
    review_template,
    select_samples,
    write_review_set,
)

UTC = "UTC"
PERIODS = EvaluationPeriods(
    evaluation_start=pd.Timestamp("2024-01-08", tz=UTC),
    evaluation_end=pd.Timestamp("2024-01-16", tz=UTC),
    holdout_fraction=0.25,
    holdout_start=pd.Timestamp("2024-01-14", tz=UTC),
    problem_start=pd.Timestamp("2024-01-16", tz=UTC),
    frozen_on=date(2024, 1, 1),
    excluded=(
        ExcludedRange(pd.Timestamp("2024-01-10", tz=UTC), pd.Timestamp("2024-01-11", tz=UTC), "x"),
    ),
)
START, END = pd.Timestamp("2024-01-08", tz=UTC), pd.Timestamp("2024-01-14", tz=UTC)
CONFIG = """[periods]
evaluation_start = "2024-01-08T00:00:00Z"
evaluation_end = "2024-01-16T00:00:00Z"
holdout_fraction = 0.25
holdout_start = "2024-01-14T00:00:00Z"
problem_start = "2024-01-16T00:00:00Z"
frozen_on = "2024-01-01"
"""


def detections() -> pd.DataFrame:
    """One detection per hour from 2024-01-08 02:00 to 2024-01-15 23:00 UTC (some in the
    excluded range and the holdout)."""
    pens = pd.date_range("2024-01-08 02:00", "2024-01-15 23:00", freq="1h", tz=UTC)
    rows = []
    for i, pen in enumerate(pens):
        reached = i % 3 == 0
        rows.append({
            "side": "long" if i % 2 == 0 else "short",
            "sweep_type": "TBS" if i % 4 else "TS",
            "level": 2000.0,
            "level_anchor_utc": (pen - pd.Timedelta(hours=2)).isoformat(),
            "penetration_utc": pen.isoformat(),
            "sweep_known_utc": (pen + pd.Timedelta(minutes=5)).isoformat(),
            "sweep_extreme": 1999.5,
            "bias_4h": "BULLISH",
            "context_1h": bool(i % 2),
            "shift_outcome": "shift" if reached else "invalidated",
            "shift_utc": (pen + pd.Timedelta(minutes=30)).isoformat() if reached else None,
            "shift_level": 2001.0 if reached else None,
            "cisd_level": 2000.5,
            "cisd_utc": (pen + pd.Timedelta(minutes=20)).isoformat() if reached else None,
            "aligned": i % 5 != 0,
        })
    return pd.DataFrame(rows)


def test_same_seed_gives_the_same_sample() -> None:
    frame = detections()
    first = select_samples(frame, PERIODS, seed=7, n=10, start=START, end=END)
    again = select_samples(frame, PERIODS, seed=7, n=10, start=START, end=END)
    other = select_samples(frame, PERIODS, seed=8, n=10, start=START, end=END)
    pd.testing.assert_frame_equal(first.rows, again.rows)
    assert list(first.rows["source_row"]) != list(other.rows["source_row"])
    assert list(first.rows["sample"]) == list(range(1, 11))
    assert first.rows["penetration_utc"].is_monotonic_increasing


def test_samples_stay_in_sample() -> None:
    frame = detections()
    everything = select_samples(frame, PERIODS, seed=1, n=1, start=START, end=END)
    rows = select_samples(frame, PERIODS, seed=1, n=everything.pool, start=START, end=END).rows
    times = pd.to_datetime(rows["penetration_utc"], utc=True)
    assert all(PERIODS.classify(t) == "in_sample" for t in times)
    assert (times < PERIODS.holdout_start).all()
    assert everything.pool == 6 * 24 - 2 - 24  # from 02:00 on day one; 2024-01-10 excluded


def test_a_range_into_the_holdout_is_refused() -> None:
    with pytest.raises(PermissionError, match="holdout"):
        select_samples(detections(), PERIODS, seed=1, n=1, start=START,
                       end=END + pd.Timedelta(minutes=5))


def test_filters_and_too_few_rows() -> None:
    frame = detections()
    chosen = SampleFilter(aligned=True, reached_cisd=True, side="long")
    rows = select_samples(frame, PERIODS, seed=3, n=5, start=START, end=END, filters=chosen).rows
    assert (rows["side"] == "long").all() and rows["aligned"].all()
    assert (rows["shift_outcome"] == "shift").all() and rows["cisd_utc"].notna().all()
    with pytest.raises(ValueError, match="rows match"):
        select_samples(frame, PERIODS, seed=3, n=500, start=START, end=END, filters=chosen)


def test_bars_are_cut_at_the_holdout() -> None:
    raw = pd.DataFrame({"timestamp": ["2024-01-13 23:55:00", "2024-01-14 05:00:00",
                                      "2024-01-15 01:00:00", "not a time"]})
    assert len(pre_holdout_raw(raw, PERIODS)) == 3  # one-day margin, unparseable kept
    bars = pd.DataFrame({"timestamp": pd.to_datetime(
        ["2024-01-13 23:55", "2024-01-14 00:00"], utc=True)})
    assert list(pre_holdout(bars, PERIODS)["timestamp"]) == [bars["timestamp"][0]]


def test_review_set_files_and_template(tmp_path: Path) -> None:
    selection = select_samples(detections(), PERIODS, seed=5, n=4, start=START, end=END)
    bars = open_session_bars("2024-01-08", "2024-01-14")
    out = write_review_set(selection, bars, tmp_path / "set", {"id": "x"}, "detections.csv")
    names = sorted(p.name for p in out.iterdir())
    assert names == ["index.html", "meta.json", "review_template.md", "sample_01.svg",
                     "sample_02.svg", "sample_03.svg", "sample_04.svg", "samples.csv"]
    assert (out / "sample_01.svg").read_text(encoding="utf-8").startswith("<svg")
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    assert meta["seed"] == 5 and meta["source_rows"] == list(selection.rows["source_row"])
    template = review_template(selection)
    assert template.count("|  |  |  |\n") >= 4 and "recall" in template
    with pytest.raises(FileExistsError):
        write_review_set(selection, bars, out, {}, "detections.csv")


def test_cli_samples_are_reproducible(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                      capsys: pytest.CaptureFixture[str]) -> None:
    bars = write_csv(open_session_bars("2024-01-08", "2024-01-16"), tmp_path / "bars.csv")
    found = tmp_path / "detections.csv"
    detections().to_csv(found, index=False)
    config = tmp_path / "periods.toml"
    config.write_text(CONFIG, encoding="utf-8")

    def run(name: str, *extra: str) -> Path:
        monkeypatch.setattr("sys.argv", [
            "sia", "mentor-samples", str(bars), "--source-timezone", "UTC",
            "--detections", str(found), "--config", str(config), "--seed", "11", "--n", "6",
            "--start", "2024-01-08", "--end", "2024-01-14", "--reached-cisd", *extra,
            "--output-dir", str(tmp_path / name),
        ])
        main()
        return Path(json.loads(capsys.readouterr().out)["output"])

    first, second = run("a"), run("b")
    assert (first / "samples.csv").read_text() == (second / "samples.csv").read_text()
    rows = pd.read_csv(first / "samples.csv")
    assert (rows["shift_outcome"] == "shift").all()
    filtered = pd.read_csv(run("c", "--aligned", "--side", "short") / "samples.csv")
    assert (filtered["side"] == "short").all() and filtered["aligned"].all()


def test_cli_refuses_a_range_into_the_holdout(tmp_path: Path,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    found = tmp_path / "detections.csv"
    detections().to_csv(found, index=False)
    config = tmp_path / "periods.toml"
    config.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setattr("sys.argv", [
        "sia", "mentor-samples", str(tmp_path / "missing.csv"), "--source-timezone", "UTC",
        "--detections", str(found), "--config", str(config), "--seed", "1",
        "--start", "2024-01-08", "--end", "2024-01-15", "--output-dir", str(tmp_path / "x"),
    ])
    with pytest.raises(PermissionError, match="holdout"):
        main()
    assert not (tmp_path / "x").exists()

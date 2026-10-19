from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trading_agent.cli import main

BarFactory = Callable[[str, str], pd.DataFrame]
CsvWriter = Callable[[pd.DataFrame, Path], Path]


def _run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *argv: str) -> dict:
    monkeypatch.setattr("sys.argv", ["sia", *argv])
    main()
    return json.loads(capsys.readouterr().out)  # type: ignore[no-any-return]


def test_mentor_load_prints_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    bars: BarFactory,
    csv_writer: CsvWriter,
) -> None:
    source = bars("2024-01-08 10:00", "2024-01-09 02:00")
    source = source[source["timestamp"] != pd.Timestamp("2024-01-08 15:00", tz="UTC")]
    path = csv_writer(source, tmp_path / "xauusd.csv")

    summary = _run(monkeypatch, capsys, "mentor-load", str(path), "--source-timezone", "UTC")

    assert summary["rows_loaded"] == len(source)
    assert summary["first_open_utc"] == "2024-01-08T10:00:00+00:00"
    assert summary["first_open_wib"] == "2024-01-08T17:00:00+07:00"
    assert summary["gaps_expected"] == 1  # daily break
    assert summary["gaps_unexpected"] == 1
    assert summary["unexpected_gaps"][0]["start_utc"] == "2024-01-08T15:00:00+00:00"
    assert summary["candles"]["4h"]["grid_anchor"] == "17:00"
    assert summary["candles"]["4h"]["incomplete"] == 1  # the 14:00 UTC candle
    assert summary["candles"]["1h"]["incomplete"] == 1
    assert summary["closed_session_flat_bars_dropped"] == 0


def test_mentor_verify_htf_reports_and_fails_on_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    bars: BarFactory,
    csv_writer: CsvWriter,
) -> None:
    source = bars("2024-01-08 10:00", "2024-01-08 14:00")
    path = csv_writer(source, tmp_path / "xauusd.csv")
    reference = tmp_path / "tradingview.csv"
    ohlc = [source["open"].iloc[0], source["high"].max(), source["low"].min()]
    pd.DataFrame(
        {
            "timestamp": ["2024-01-08 17:00"],
            "open": [ohlc[0]],
            "high": [ohlc[1]],
            "low": [ohlc[2]],
            "close": [source["close"].iloc[-1]],
        }
    ).to_csv(reference, index=False)
    argv = [
        "mentor-verify-htf",
        str(path),
        str(reference),
        "--source-timezone",
        "UTC",
        "--reference-timezone",
        "Asia/Jakarta",
        "--tolerance",
        "0.01",
    ]

    result = _run(monkeypatch, capsys, *argv)

    assert result["all_within_tolerance"]
    assert result["candles"][0]["open_time_utc"] == "2024-01-08T10:00:00+00:00"
    assert result["candles"][0]["complete"]

    pd.DataFrame(
        {"timestamp": ["2024-01-08 17:00"], "open": [1.0], "high": [1.0], "low": [1.0],
         "close": [1.0]}
    ).to_csv(reference, index=False)
    monkeypatch.setattr("sys.argv", ["sia", *argv])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 1
    assert not json.loads(capsys.readouterr().out)["all_within_tolerance"]


def test_mentor_detect_exports_a_new_csv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    bars: BarFactory,
    csv_writer: CsvWriter,
) -> None:
    source = bars("2024-01-08 00:00", "2024-01-10 00:00")
    noise = np.cumsum(np.random.default_rng(5).normal(0, 0.8, len(source)))
    for column in ("open", "high", "low", "close"):
        source[column] = source[column] + noise
    path = csv_writer(source, tmp_path / "xauusd.csv")
    output = tmp_path / "detections.csv"
    argv = ["mentor-detect", str(path), "--source-timezone", "UTC", "--output", str(output)]

    summary = _run(monkeypatch, capsys, *argv)

    frame = pd.read_csv(output)
    assert summary["sweeps"] == len(frame) > 0
    assert set(frame["side"]) <= {"long", "short"}
    assert {"penetration_wib", "sweep_extreme", "shift_outcome", "cisd_level"} <= set(frame.columns)
    monkeypatch.setattr("sys.argv", ["sia", *argv])
    with pytest.raises(FileExistsError):
        main()


def test_mentor_backtest_runs_a_grid_without_the_holdout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    bars: BarFactory,
    csv_writer: CsvWriter,
) -> None:
    source = bars("2024-01-08 00:00", "2024-01-16 00:00")
    walk = np.cumsum(np.random.default_rng(9).normal(0, 0.8, len(source)))
    for column in ("open", "high", "low", "close"):
        source[column] = source[column] + walk
    path = csv_writer(source, tmp_path / "xauusd.csv")
    config = tmp_path / "periods.toml"
    config.write_text(
        "[periods]\n"
        'evaluation_start = "2024-01-08T00:00:00Z"\n'
        'evaluation_end = "2024-01-16T00:00:00Z"\n'
        "holdout_fraction = 0.25\n"
        'holdout_start = "2024-01-14T00:00:00Z"\n'
        'problem_start = "2024-01-16T00:00:00Z"\n'
        'frozen_on = "2024-01-01"\n'
        "[grids.tiny]\n"
        "spread = [0.2, 0.3]\n"
        "min_rr = [0.5]\n"
        "context_1h = [false]\n",
        encoding="utf-8",
    )
    argv = [
        "mentor-backtest", str(path), "--source-timezone", "UTC", "--config", str(config),
        "--grid", "tiny", "--output-root", str(tmp_path / "runs"),
        "--experiment-log", str(tmp_path / "log.jsonl"),
    ]

    summary = _run(monkeypatch, capsys, *argv)

    assert summary["runs"] == 2 and summary["holdout_included"] is False
    runs = sorted((tmp_path / "runs").iterdir())
    assert len(runs) == 2
    for run in runs:
        frame = pd.read_csv(run / "setups.csv")
        assert len(frame) > 0
        assert "holdout" not in set(frame["period"])
    assert len((tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()) == 2


def test_mentor_report_writes_markdown_and_json_without_the_holdout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    bars: BarFactory,
    csv_writer: CsvWriter,
) -> None:
    source = bars("2024-01-08 00:00", "2024-02-17 00:00")
    walk = np.cumsum(np.random.default_rng(11).normal(0, 0.8, len(source)))
    for column in ("open", "high", "low", "close"):
        source[column] = source[column] + walk
    path = csv_writer(source, tmp_path / "xauusd.csv")
    config = tmp_path / "config.toml"
    config.write_text(
        "[periods]\n"
        'evaluation_start = "2024-01-08T00:00:00Z"\n'
        'evaluation_end = "2024-02-16T00:00:00Z"\n'
        "holdout_fraction = 0.25\n"
        'holdout_start = "2024-02-06T00:00:00Z"\n'
        'problem_start = "2024-02-16T00:00:00Z"\n'
        'frozen_on = "2024-01-01"\n'
        "[grids.mandatory]\n"
        "spread = [0.2, 0.3]\n"
        "[grids.walk_forward]\n"
        "min_rr = [1.5, 2.0]\n"
        "[holdout_preregistration]\n"
        'registered_on = "2024-01-01"\n'
        "common = { spread = 0.3 }\n"
        'configs = [{ sweep_variant = "ANY", context_1h = false }]\n',
        encoding="utf-8",
    )
    output = tmp_path / "reports" / "report.md"
    log = tmp_path / "log.jsonl"
    argv = [
        "mentor-report", str(path), "--source-timezone", "UTC", "--config", str(config),
        "--output", str(output), "--json-output", str(tmp_path / "report.json"),
        "--output-root", str(tmp_path / "runs"), "--experiment-log", str(log), "--seeds", "3",
    ]

    summary = _run(monkeypatch, capsys, *argv)

    text = output.read_text(encoding="utf-8")
    assert "not an edge-gate evaluation" in text
    assert "The holdout is closed" in text
    assert f"{summary['trials_logged']} mentor backtest runs are logged" in text
    payload = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert len(payload["main"]) == 1 and len(payload["grid"]) == 2
    assert len(payload["main"][0]["aligned"]["expectancy"]) == 3
    for run in (tmp_path / "runs").iterdir():
        logged = json.loads((run / "run.json").read_text(encoding="utf-8"))
        assert logged["holdout_included"] is False
    monkeypatch.setattr("sys.argv", ["sia", *argv])
    with pytest.raises(FileExistsError):
        main()

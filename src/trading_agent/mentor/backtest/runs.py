"""Variant grids, cached market preparation, run output and the experiment log (spec R-V2,
R-V3a, R-EN3 to R-EN5).

Each run writes a new directory (never overwritten) with ``setups.csv`` (every setup and its
fate) and ``run.json`` (parameters, data identity, counts), and appends one line to the
append-only experiment log, so every variant tried is counted as a trial.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import subprocess
import tomllib
from collections import Counter
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from trading_agent.artifacts import encode_json_value
from trading_agent.backtest.comparison import append_experiment_log
from trading_agent.mentor.backtest.engine import RunResult
from trading_agent.mentor.data.sessions import WIB
from trading_agent.mentor.detectors.series import Candles
from trading_agent.mentor.strategy.market import SideMarket, prepare_market
from trading_agent.mentor.strategy.params import SetupParams

_NOT_GRIDDABLE = {"instrument", "grid"}


def load_grid(config: Path, name: str, base: SetupParams | None = None) -> tuple[SetupParams, ...]:
    """Cartesian product of the lists in ``[grids.<name>]`` applied to ``base``."""
    with config.open("rb") as handle:
        grids: dict[str, Any] = tomllib.load(handle).get("grids", {})
    if name not in grids:
        raise ValueError(f"Unknown grid {name!r}; defined: {sorted(grids)}")
    allowed = {f.name for f in fields(SetupParams)} - _NOT_GRIDDABLE
    spec: dict[str, list[Any]] = grids[name]
    unknown = sorted(set(spec) - allowed)
    if unknown:
        raise ValueError(f"Grid {name!r} names unknown parameters: {unknown}")
    base = base or SetupParams()
    keys = list(spec)
    return tuple(
        replace(base, **dict(zip(keys, values, strict=True)))
        for values in itertools.product(*(spec[key] for key in keys))
    )


@dataclass
class MarketCache:
    """Prepared markets per detector-relevant parameter set (k, doji rule, ATR period, grid)."""

    c5: Candles
    c4: Candles
    c1: Candles
    _cache: dict[tuple[Any, ...], tuple[SideMarket, SideMarket]] | None = None

    def get(self, params: SetupParams) -> tuple[SideMarket, SideMarket]:
        key = (params.k, params.doji_rule, params.atr_period, params.grid, params.instrument)
        if self._cache is None:
            self._cache = {}
        if key not in self._cache:
            self._cache[key] = prepare_market(self.c5, self.c4, self.c1, params)
        return self._cache[key]


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_version(repository: Path) -> dict[str, Any]:
    """The git commit and whether tracked files differ from it (unknown outside git)."""
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repository, capture_output=True, text=True,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"], cwd=repository,
            capture_output=True, text=True, check=True,
        ).stdout.strip() != ""
    except (OSError, subprocess.CalledProcessError):
        return {"commit": "unknown", "dirty": None}
    return {"commit": head, "dirty": dirty}


def params_id(params: SetupParams) -> str:
    text = json.dumps(params.describe(), sort_keys=True, default=encode_json_value)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def counts(result: RunResult) -> dict[str, dict[str, int]]:
    """Setups per period and status/reason; no performance numbers."""
    table: dict[str, Counter[str]] = {}
    for record in result.records:
        table.setdefault(record.period, Counter())[f"{record.status}:{record.reason}"] += 1
    return {period: dict(sorted(c.items())) for period, c in sorted(table.items())}


def records_frame(result: RunResult) -> pd.DataFrame:
    frame = pd.DataFrame([asdict(record) for record in result.records])
    if frame.empty:
        return frame
    for column in [c for c in frame.columns if c.endswith("_time")]:
        values = pd.to_datetime(frame[column], utc=True)
        frame[column] = values.map(lambda ts: None if pd.isna(ts) else ts.isoformat())
        frame[column.replace("_time", "_wib")] = values.map(
            lambda ts: None if pd.isna(ts) else ts.tz_convert(WIB).isoformat()
        )
    return frame


def write_run(
    result: RunResult,
    output_root: Path,
    identity: dict[str, Any],
    experiment_log: Path,
    holdout_approval: str | None = None,
    compress: bool = False,
) -> Path:
    """Write ``<output_root>/<run id>/`` and append the experiment log; never overwrites."""
    created = datetime.now(UTC)
    run_id = f"{created.strftime('%Y%m%dT%H%M%S%fZ')}-{params_id(result.params)}"
    directory = output_root / run_id
    directory.mkdir(parents=True, exist_ok=False)
    frame = records_frame(result)
    if compress:
        frame.to_csv(directory / "setups.csv.gz", index=False, compression="gzip", mode="x")
    else:
        with (directory / "setups.csv").open("x", encoding="utf-8", newline="") as handle:
            frame.to_csv(handle, index=False)
    summary = {
        "run_id": run_id,
        "created_utc": created.isoformat(),
        "kind": "mentor_backtest",
        "params": result.params.describe(),
        "params_id": params_id(result.params),
        "holdout_included": result.holdout_included,
        "holdout_approval": holdout_approval,
        "identity": identity,
        "counts": counts(result),
    }
    with (directory / "run.json").open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, sort_keys=True, default=encode_json_value)
    append_experiment_log(experiment_log, [{**summary, "output": str(directory)}])
    return directory



def load_preregistered(config: Path, base: SetupParams | None = None) -> tuple[SetupParams, ...]:
    """The holdout configurations pre-registered in ``[holdout_preregistration]`` (R-V8)."""
    with config.open("rb") as handle:
        section: dict[str, Any] = tomllib.load(handle).get("holdout_preregistration", {})
    if not section:
        return ()
    base = replace(base or SetupParams(), **section.get("common", {}))
    return tuple(replace(base, **item) for item in section["configs"])


def require_preregistered(params: SetupParams, preregistered: tuple[SetupParams, ...]) -> None:
    """Fail closed: the holdout may only run a pre-registered parameter set, exactly (R-V8)."""
    allowed = {params_id(item) for item in preregistered}
    if params_id(params) not in allowed:
        raise PermissionError(
            f"Parameter set {params_id(params)} is not pre-registered for the holdout; "
            f"allowed: {sorted(allowed)}"
        )


def preregistration_record(config: Path, preregistered: tuple[SetupParams, ...]) -> dict[str, Any]:
    return {
        "kind": "holdout_preregistration",
        "logged_at": datetime.now(UTC).isoformat(),
        "config": {str(config): file_sha256(config)},
        "code": code_version(Path.cwd()),
        "configs": [
            {"params_id": params_id(item), "params": item.describe()} for item in preregistered
        ],
        "rule": "The holdout may only evaluate these parameter sets, exactly.",
    }

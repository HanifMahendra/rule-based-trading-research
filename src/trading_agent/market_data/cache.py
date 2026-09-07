"""Atomic, checksummed local cache for normalized market data."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from dataclasses import asdict
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd

from trading_agent.governance import DatasetTier, cache_tier
from trading_agent.market_data.models import NormalizedMarketData


def write_cache(dataset: NormalizedMarketData, cache_root: Path) -> tuple[Path, Path]:
    symbol = dataset.report.symbol
    source = dataset.report.source
    target_dir = cache_root / "cache" / "daily" / source
    target_dir.mkdir(parents=True, exist_ok=True)
    data_path = target_dir / f"{symbol}.csv.gz"
    manifest_path = target_dir / f"{symbol}.manifest.json"

    csv_bytes = dataset.frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
    digest = hashlib.sha256(csv_bytes).hexdigest()
    manifest = asdict(dataset.report)
    manifest["missing_weekdays"] = [value.isoformat() for value in dataset.report.missing_weekdays]
    manifest["adjustment_status"] = dataset.report.adjustment_status.value
    manifest["content_sha256"] = digest
    manifest["format_version"] = 1
    manifest["validation_tier"] = DatasetTier.RESEARCH_ONLY.value

    _atomic_write_gzip(data_path, csv_bytes)
    _atomic_write_text(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return data_path, manifest_path


def read_cache(data_path: Path) -> pd.DataFrame:
    manifest_path = data_path.with_name(data_path.name.removesuffix(".csv.gz") + ".manifest.json")
    with gzip.open(data_path, "rb") as handle:
        csv_bytes = handle.read()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    tier = cache_tier(manifest.get("validation_tier", DatasetTier.RESEARCH_ONLY.value))
    actual = hashlib.sha256(csv_bytes).hexdigest()
    if actual != manifest["content_sha256"]:
        raise ValueError(f"Cache checksum mismatch: {data_path}")
    # Parse exactly the bytes that passed verification, not a second filesystem read.
    frame = pd.read_csv(BytesIO(csv_bytes), parse_dates=["timestamp"])
    frame.attrs["validation_tier"] = tier.value
    frame.attrs["source_content_sha256"] = actual
    return frame


def _atomic_write_gzip(path: Path, content: bytes) -> None:
    with NamedTemporaryFile(mode="wb", dir=path.parent, delete=False, suffix=".tmp") as raw:
        temporary_path = Path(raw.name)
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as compressed:
            compressed.write(content)
    os.replace(temporary_path, path)


def _atomic_write_text(path: Path, content: str) -> None:
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
    ) as handle:
        temporary_path = Path(handle.name)
        handle.write(content)
    os.replace(temporary_path, path)

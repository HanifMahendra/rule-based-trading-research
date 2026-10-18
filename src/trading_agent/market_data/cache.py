"""Atomic, checksummed, never-overwritten local cache for normalized market data.

Format v1 (legacy) lives at ``cache/daily/<source>/<SYMBOL>.csv.gz``. Format v2 snapshots live
at ``cache/daily/<source>/snapshots/<snapshot_id>/<SYMBOL>.csv.gz``; every ingestion run creates
a new snapshot directory, so earlier inputs stay reproducible. Writers never replace a file.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import pandas as pd

from trading_agent.governance import DatasetTier, cache_tier
from trading_agent.market_data.models import NormalizedMarketData

SUPPORTED_FORMATS = (1, 2)


@dataclass(frozen=True)
class RetrievalRecord:
    """How a v2 snapshot entry was obtained. It records identity, not historic availability."""

    retrieved_at: datetime
    request: Mapping[str, str]
    calendar: str
    timeframe: str = "1d"
    provider_events: Any = None  # Raw provider corporate-action payload, stored verbatim.
    extra: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.retrieved_at.tzinfo is None:
            raise ValueError("retrieved_at must be timezone-aware")


def snapshot_id(retrieved_at: datetime) -> str:
    if retrieved_at.tzinfo is None:
        raise ValueError("retrieved_at must be timezone-aware")
    return pd.Timestamp(retrieved_at).tz_convert("UTC").strftime("%Y%m%dT%H%M%S%fZ")


def create_snapshot(data_dir: Path, source: str, retrieved_at: datetime) -> Path:
    """Create a new, empty snapshot directory; an existing one is never reused."""
    parent = data_dir / "cache" / "daily" / source.strip().lower() / "snapshots"
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / snapshot_id(retrieved_at)
    target.mkdir(exist_ok=False)
    return target


def _manifest(dataset: NormalizedMarketData, digest: str, version: int) -> dict[str, Any]:
    manifest = asdict(dataset.report)
    manifest["missing_weekdays"] = [value.isoformat() for value in dataset.report.missing_weekdays]
    manifest["adjustment_status"] = dataset.report.adjustment_status.value
    manifest["content_sha256"] = digest
    manifest["format_version"] = version
    manifest["validation_tier"] = DatasetTier.RESEARCH_ONLY.value
    return manifest


def _encoded(dataset: NormalizedMarketData) -> tuple[bytes, str]:
    csv_bytes = dataset.frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
    return csv_bytes, hashlib.sha256(csv_bytes).hexdigest()


def write_cache(dataset: NormalizedMarketData, cache_root: Path) -> tuple[Path, Path]:
    """Legacy v1 writer, retained for fixtures and compatibility; it refuses to overwrite."""
    symbol = dataset.report.symbol
    target_dir = cache_root / "cache" / "daily" / dataset.report.source
    target_dir.mkdir(parents=True, exist_ok=True)
    data_path = target_dir / f"{symbol}.csv.gz"
    manifest_path = target_dir / f"{symbol}.manifest.json"
    csv_bytes, digest = _encoded(dataset)
    manifest = _manifest(dataset, digest, 1)
    _refuse_existing(data_path, manifest_path)
    _atomic_create_gzip(data_path, csv_bytes)
    _atomic_create_text(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return data_path, manifest_path


def write_snapshot_entry(
    dataset: NormalizedMarketData, snapshot_dir: Path, retrieval: RetrievalRecord
) -> tuple[Path, Path]:
    """Write one symbol into a v2 snapshot with its retrieval metadata."""
    if not snapshot_dir.is_dir():
        raise ValueError(f"Snapshot directory does not exist: {snapshot_dir}")
    if (snapshot_dir.parent.name, snapshot_dir.parent.parent.name) != (
        "snapshots",
        dataset.report.source,
    ):
        raise ValueError("Snapshot directory does not belong to this dataset's source")
    symbol = dataset.report.symbol
    data_path = snapshot_dir / f"{symbol}.csv.gz"
    manifest_path = snapshot_dir / f"{symbol}.manifest.json"
    csv_bytes, digest = _encoded(dataset)
    manifest = _manifest(dataset, digest, 2)
    manifest.update(
        {
            "snapshot_id": snapshot_dir.name,
            "retrieved_at": pd.Timestamp(retrieval.retrieved_at).tz_convert("UTC").isoformat(),
            "timeframe": retrieval.timeframe,
            "request": dict(retrieval.request),
            "provider_events": retrieval.provider_events,
            "closed_bar_guard": {
                "calendar": retrieval.calendar,
                "dropped_unclosed": [ts.isoformat() for ts in dataset.dropped_unclosed],
            },
            "extra": dict(retrieval.extra),
        }
    )
    # Serialize before any file exists so a non-JSON provider payload cannot leave a
    # data file without its manifest.
    manifest_text = json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False) + "\n"
    _refuse_existing(data_path, manifest_path)
    _atomic_create_gzip(data_path, csv_bytes)
    _atomic_create_text(manifest_path, manifest_text)
    return data_path, manifest_path


def read_manifest(data_path: Path) -> dict[str, Any]:
    manifest_path = data_path.with_name(data_path.name.removesuffix(".csv.gz") + ".manifest.json")
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    return manifest


def read_cache(data_path: Path) -> pd.DataFrame:
    with gzip.open(data_path, "rb") as handle:
        csv_bytes = handle.read()
    manifest = read_manifest(data_path)
    version = manifest.get("format_version")
    if version not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported cache format_version: {version!r}")
    if version == 1:
        tier = cache_tier(manifest.get("validation_tier", DatasetTier.RESEARCH_ONLY.value))
    else:
        # v2 must declare its tier explicitly; there is no legacy default.
        tier = cache_tier(manifest.get("validation_tier"))
    actual = hashlib.sha256(csv_bytes).hexdigest()
    if actual != manifest["content_sha256"]:
        raise ValueError(f"Cache checksum mismatch: {data_path}")
    # Parse exactly the bytes that passed verification, not a second filesystem read.
    frame = pd.read_csv(BytesIO(csv_bytes), parse_dates=["timestamp"])
    frame.attrs["validation_tier"] = tier.value
    frame.attrs["source_content_sha256"] = actual
    frame.attrs["cache_format_version"] = version
    return frame


def _refuse_existing(*paths: Path) -> None:
    existing = [str(path) for path in paths if path.exists()]
    if existing:
        raise FileExistsError(f"Refusing to overwrite cached market data: {existing}")


def _publish_exclusive(temporary: Path, target: Path) -> None:
    """Atomically move a finished temporary file into place, failing if the target exists."""
    try:
        if os.name == "nt":
            os.rename(temporary, target)  # Windows rename never replaces an existing file.
        else:
            os.link(temporary, target)  # POSIX rename would replace; a hard link cannot.
    except FileExistsError as exc:
        raise FileExistsError(f"Refusing to overwrite cached market data: {target}") from exc
    finally:
        temporary.unlink(missing_ok=True)


def _atomic_create_gzip(path: Path, content: bytes) -> None:
    with NamedTemporaryFile(mode="wb", dir=path.parent, delete=False, suffix=".tmp") as raw:
        temporary_path = Path(raw.name)
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as compressed:
            compressed.write(content)
    _publish_exclusive(temporary_path, path)


def _atomic_create_text(path: Path, content: str) -> None:
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
    ) as handle:
        temporary_path = Path(handle.name)
        handle.write(content)
    _publish_exclusive(temporary_path, path)

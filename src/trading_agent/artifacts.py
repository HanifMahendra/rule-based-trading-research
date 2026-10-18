"""Deterministic, never-overwritten JSON research artifacts shared by all research modules."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any


def encode_json_value(value: object) -> str:
    """JSON fallback: Decimal as exact text, dates as ISO strings; anything else fails."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"Unsupported report value: {type(value).__name__}")


def write_json_exclusive(report: Any, path: Path) -> None:
    """Refuse to overwrite an existing experiment. Caller owns artifact retention."""
    encoded = json.dumps(
        report, default=encode_json_value, allow_nan=False, sort_keys=True, indent=2
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded + "\n")

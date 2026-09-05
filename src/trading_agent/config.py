"""Typed application configuration with fail-closed safety defaults."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class BrokerMode(StrEnum):
    PAPER = "PAPER"


class Settings(BaseSettings):
    """Environment-backed settings. Live mode is intentionally unrepresentable."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SIA_",
        extra="ignore",
    )

    environment: str = "development"
    log_level: str = "INFO"
    broker_mode: BrokerMode = BrokerMode.PAPER
    trading_halted: bool = True
    database_url: str = "postgresql+psycopg://trading_agent:change-me@localhost:5432/trading_agent"
    data_dir: Path = Path("data")
    market_data_start: date = date(2018, 1, 1)
    market_data_universe: Annotated[tuple[str, ...], NoDecode] = Field(
        default=("AAPL", "MSFT", "AMZN", "GOOGL", "META", "NVDA", "JPM", "SPY")
    )

    @field_validator("market_data_universe", mode="before")
    @classmethod
    def parse_universe(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(part.strip().upper() for part in value.split(",") if part.strip())
        return value

    @field_validator("market_data_universe")
    @classmethod
    def validate_universe(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not 5 <= len(value) <= 10:
            raise ValueError("market_data_universe must contain between 5 and 10 symbols")
        if len(set(value)) != len(value):
            raise ValueError("market_data_universe contains duplicates")
        return value


def get_settings() -> Settings:
    return Settings()

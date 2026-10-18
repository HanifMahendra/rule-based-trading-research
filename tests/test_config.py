import pytest
from pydantic import ValidationError

from trading_agent.config import BrokerMode, Settings


def test_safety_defaults_fail_closed() -> None:
    settings = Settings(_env_file=None)
    assert settings.broker_mode is BrokerMode.PAPER
    assert settings.trading_halted is True


def test_live_mode_is_not_representable() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, broker_mode="LIVE")


def test_universe_parses_from_environment_string() -> None:
    settings = Settings(
        _env_file=None,
        market_data_universe="aapl,msft,amzn,googl,spy",
    )
    assert settings.market_data_universe == ("AAPL", "MSFT", "AMZN", "GOOGL", "SPY")


def test_committed_environment_template_loads() -> None:
    settings = Settings(_env_file=".env.example")
    assert settings.market_data_universe[0] == "AAPL"
    assert settings.broker_mode == BrokerMode.PAPER


def test_placeholder_database_password_fails_closed_for_connections() -> None:
    from trading_agent.config import Settings, require_database_url

    with pytest.raises(ValueError, match="placeholder"):
        require_database_url(Settings(_env_file=None))  # type: ignore[call-arg]
    local = "postgresql+psycopg://trading_agent:s3cret@localhost:5432/trading_agent"
    assert require_database_url(Settings(_env_file=None, database_url=local)) == local  # type: ignore[call-arg]

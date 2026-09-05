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

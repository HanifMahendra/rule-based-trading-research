from __future__ import annotations

import json
from datetime import date
from io import BytesIO

import pytest

from trading_agent.market_data.providers import StooqProvider, YahooChartProvider


class FakeResponse(BytesIO):
    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def test_stooq_provider_parses_csv(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    payload = b"Date,Open,High,Low,Close,Volume\n2024-01-02,10,11,9,10.5,100\n"

    def fake_urlopen(*_: object, **__: object) -> FakeResponse:
        return FakeResponse(payload)

    monkeypatch.setattr("trading_agent.market_data.providers.urlopen", fake_urlopen)
    frame = StooqProvider().fetch_daily("AAPL", date(2024, 1, 1), date(2024, 1, 3))
    assert frame.columns.tolist() == ["date", "open", "high", "low", "close", "volume"]
    assert frame.loc[0, "close"] == 10.5


def test_stooq_provider_rejects_browser_challenge(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    def fake_urlopen(*_: object, **__: object) -> FakeResponse:
        return FakeResponse(b"<!doctype html><html>verification</html>")

    monkeypatch.setattr("trading_agent.market_data.providers.urlopen", fake_urlopen)
    with pytest.raises(ValueError, match="no daily data"):
        StooqProvider().fetch_daily("AAPL", date(2024, 1, 1), date(2024, 1, 3))


def test_yahoo_provider_applies_adjustment_factor(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    payload = {
        "chart": {
            "error": None,
            "result": [
                {
                    "timestamp": [1704153600, 1704240000],
                    "events": {"splits": {"one": {"numerator": 2, "denominator": 1}}},
                    "indicators": {
                        "quote": [
                            {
                                "open": [100, 52], "high": [102, 54], "low": [98, 50],
                                "close": [100, 52], "volume": [1000, 2000],
                            }
                        ],
                        "adjclose": [{"adjclose": [50, 52]}],
                    },
                }
            ],
        }
    }

    def fake_urlopen(*_: object, **__: object) -> FakeResponse:
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr("trading_agent.market_data.providers.urlopen", fake_urlopen)
    frame = YahooChartProvider().fetch_daily("AAPL", date(2024, 1, 1), date(2024, 1, 3))
    assert frame.loc[0, "open"] == 50
    assert frame.loc[0, "high"] == 51
    assert frame.loc[1, "close"] == 52
    assert "splits" in frame.attrs["corporate_actions"]

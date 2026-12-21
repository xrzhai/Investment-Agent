from __future__ import annotations

from datetime import datetime, timezone

import pytest
import requests

from harness.portfolio.market_data import MarketDataClient, MarketDataError, QuoteObservation, RefreshReport


class FakeResponse:
    def __init__(self, text: str = "", json_data=None, status_code: int = 200):
        self._text = text
        self._json_data = json_data
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    @property
    def text(self) -> str:
        return self._text

    def json(self):
        if self._json_data is None:
            raise ValueError("no json")
        return self._json_data


class FakeSession:
    def __init__(self, responses: dict[str, FakeResponse]):
        self.responses = responses
        self.calls: list[str] = []

    def get(self, url: str, timeout=None, headers=None) -> FakeResponse:
        self.calls.append(url)
        for needle, resp in self.responses.items():
            if needle in url:
                return resp
        raise MarketDataError(f"no fake response for {url}")


NOW = datetime(2026, 8, 3, tzinfo=timezone.utc)


def make_yahoo_response(price: float, **fields) -> FakeResponse:
    meta = {"regularMarketPrice": price, "regularMarketTime": int(NOW.timestamp()), **fields}
    return FakeResponse(json_data={"chart": {"result": [{"meta": meta}]}})


def make_tencent_response(price: float, timestamp="20260803080000") -> FakeResponse:
    fields = ["1", "name", "000975", str(price)] + [""] * 26 + [timestamp]
    return FakeResponse(text=f'v_sz000975="{"~".join(fields)}";')


def test_yahoo_symbol_route_and_parse():
    client = MarketDataClient(session=FakeSession({"NVDA": make_yahoo_response(206.5)}))
    obs = client.fetch_quote("NVDA", as_of=datetime(2026, 8, 3, tzinfo=timezone.utc))
    assert isinstance(obs, QuoteObservation)
    assert obs.price == 206.5
    assert obs.currency == "USD"
    assert obs.source == "yahoo_chart"


def test_tencent_symbol_route_and_parse():
    client = MarketDataClient(session=FakeSession({"sz000975": make_tencent_response(22.83)}))
    obs = client.fetch_quote("000975.SZ", as_of=datetime(2026, 8, 3, tzinfo=timezone.utc))
    assert obs.price == 22.83
    assert obs.currency == "CNY"
    assert obs.source == "tencent_qt"


def test_fx_inverts_usdcny_direction():
    # Yahoo "CNY=X" returns 1 USD = 6.7445 CNY; harness must store 1 CNY = 0.1483 USD.
    client = MarketDataClient(session=FakeSession({"CNY=X": make_yahoo_response(6.7445, currency="CNY", symbol="USDCNY=X")}))
    obs = client.fetch_fx("CNY", as_of=datetime(2026, 8, 3, tzinfo=timezone.utc))
    assert obs.symbol == "FX:CNY/USD"
    assert obs.price == pytest.approx(0.14827, abs=1e-4)
    assert obs.currency == "USD"


def test_fx_rejects_non_usd_base():
    client = MarketDataClient()
    with pytest.raises(MarketDataError):
        client.fetch_fx("CNY", base_currency="EUR")


def test_refresh_portfolio_isolates_partial_failures():
    session = FakeSession(
        {
            "NVDA": make_yahoo_response(206.5),
            "CNY=X": make_yahoo_response(6.7445, currency="CNY", symbol="USDCNY=X"),
        }
    )
    client = MarketDataClient(session=session)
    report = client.refresh_portfolio(
        ["NVDA", "GOOGL", "000975.SZ", "CASH_USD"],
        fx_pairs=[("CNY", "USD")],
        as_of=datetime(2026, 8, 3, tzinfo=timezone.utc),
    )
    assert isinstance(report, RefreshReport)
    assert report.success_count == 2  # NVDA + FX; GOOGL fails (no fake), CASH skipped
    assert report.ok is False
    assert any("GOOGL" in e for e in report.errors)


def test_malformed_yahoo_response_raises_market_data_error():
    client = MarketDataClient(session=FakeSession({"NVDA": FakeResponse(json_data={"bad": "shape"})}))
    with pytest.raises(MarketDataError):
        client.fetch_quote("NVDA")


@pytest.mark.parametrize("response", [
    FakeResponse(),
    FakeResponse(json_data={"chart": {"result": []}}),
    FakeResponse(json_data={"chart": {"result": [{"meta": {"regularMarketPrice": 100}}]}}),
    make_yahoo_response(0),
    make_yahoo_response(True),
    make_yahoo_response(float("nan")),
    make_yahoo_response(float("inf")),
    make_yahoo_response(10, currency="HKD"),
    make_yahoo_response(10, symbol="OTHER"),
    make_yahoo_response(10, regularMarketTime=NOW.timestamp() - 7 * 86400 - 1),
])
def test_bad_yahoo_input_does_not_hide_a_good_quote(response):
    session = FakeSession({"BAD": response, "GOOD": make_yahoo_response(5)})
    report = MarketDataClient(session=session).refresh_portfolio(["BAD", "GOOD"], as_of=NOW)
    assert [obs.symbol for obs in report.observed] == ["GOOD"]
    assert len(report.errors) == 1 and "BAD" in report.errors[0]


@pytest.mark.parametrize("response", [
    FakeResponse(text='v_sz000975="1~name~000975~1.23~'),
    FakeResponse(text='v_sz000975="1~name~000975~1.23"'),
    FakeResponse(text=make_tencent_response(10).text.replace("000975", "000976")),
    make_tencent_response(float("nan")),
    make_tencent_response(10, timestamp="20260726080000"),
])
def test_bad_tencent_response_is_not_timestamped_as_fresh(response):
    with pytest.raises(MarketDataError):
        MarketDataClient(session=FakeSession({"sz000975": response})).fetch_quote("000975.SZ", as_of=NOW)


def test_rate_limit_stops_only_this_provider_until_the_next_refresh():
    session = FakeSession({"AAA": FakeResponse(status_code=429), "sz000975": make_tencent_response(10)})
    client = MarketDataClient(session=session)
    report = client.refresh_portfolio(["AAA", "BBB", "000975.SZ"], fx_pairs=[("CNY", "USD")], as_of=NOW)
    assert len(session.calls) == 2
    assert [obs.symbol for obs in report.observed] == ["000975.SZ"]
    assert len(report.errors) == 3 and all("429" in error for error in report.errors)
    session.responses["AAA"] = make_yahoo_response(10)
    assert client.refresh_portfolio(["AAA"], as_of=NOW).ok
    assert len(session.calls) == 3


def test_timeout_is_sanitized_and_does_not_abort_other_requests():
    class TimedSession(FakeSession):
        def get(self, url, timeout, headers):
            assert timeout == 3
            if "SLOW" in url:
                raise requests.Timeout("private proxy details")
            return super().get(url, timeout, headers)

    session = TimedSession({"GOOD": make_yahoo_response(5)})
    report = MarketDataClient(timeout=3, session=session).refresh_portfolio(["SLOW", "GOOD"], as_of=NOW)
    assert report.success_count == 1
    assert "Timeout" in report.errors[0] and "private" not in report.errors[0]


def test_default_session_is_reused_and_closed_once_per_batch(monkeypatch):
    from unittest.mock import MagicMock

    session = MagicMock()
    session.__enter__.return_value = session
    session.get.side_effect = [make_yahoo_response(2), make_yahoo_response(7, currency="CNY")]
    factory = MagicMock(return_value=session)
    monkeypatch.setattr(requests, "Session", factory)
    report = MarketDataClient().refresh_portfolio(
        ["abc", "ABC", "cash_usd"], fx_pairs=[("cny", "usd"), ("CNY", "USD")], as_of=NOW
    )
    assert [obs.symbol for obs in report.observed] == ["ABC", "FX:CNY/USD"]
    assert session.get.call_count == 2
    factory.assert_called_once()
    session.__exit__.assert_called_once()

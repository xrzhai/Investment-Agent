"""HTTP quote and FX observations. No direct database access.

Yahoo chart avoids a local numerical stack. Configured A-shares use Tencent.
Yahoo CNY=X quotes USD/CNY and must be inverted for FX:CNY/USD.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from functools import partial

import requests
from pydantic import BaseModel

DEFAULT_TIMEOUT_SECONDS = 15
DEFAULT_STALE_DAYS = 7
USER_AGENT = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1d&interval=1d"
TENCENT_QUOTE_URL = "https://qt.gtimg.cn/q={code}"

# DB symbol -> Tencent quote code. Tencent codes: sh/sz/bj prefix + 6-digit code.
TENCENT_A_SHARE_CODES = {
    "000975.SZ": "sz000975",
    "601899.SH": "sh601899",
}


class MarketDataError(RuntimeError):
    """Raised when a quote or FX observation cannot be fetched or parsed."""


class _RateLimited(MarketDataError):
    """Stop sending to this provider for the rest of this refresh."""


class QuoteObservation(BaseModel):
    """A sourced price observation ready to persist via PortfolioStore."""

    symbol: str
    price: float
    currency: str
    as_of: datetime
    source: str
    source_ref: str | None = None


class RefreshReport(BaseModel):
    """Outcome of a portfolio-wide quote refresh."""

    observed: list[QuoteObservation]
    errors: list[str]
    as_of: datetime

    @property
    def success_count(self) -> int:
        return len(self.observed)

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass(frozen=True)
class MarketDataClient:
    """Thin HTTP client for quotes/FX. Stateless; safe to reuse."""

    timeout: int = DEFAULT_TIMEOUT_SECONDS
    session: requests.Session | None = None
    stale_after_days: int = DEFAULT_STALE_DAYS

    def _get(self, url: str) -> requests.Response:
        session = self.session or requests
        try:
            response = session.get(url, timeout=self.timeout, headers=USER_AGENT)
            if response.status_code == 429:
                raise _RateLimited("HTTP 429; retry later")
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            # Proxy exceptions can contain credentials and request URLs.
            status = f" HTTP {exc.response.status_code}" if exc.response is not None else ""
            raise MarketDataError(f"{type(exc).__name__}{status}") from exc

    # ------------------------------------------------------------------
    # Public fetchers
    # ------------------------------------------------------------------

    def fetch_quote(self, symbol: str, *, as_of: datetime | None = None) -> QuoteObservation:
        """Fetch a price for a portfolio symbol, routing by suffix.

        A-share symbols (``.SZ``/``.SH``) go to Tencent; everything else
        (US equities, crypto, ETFs) goes to Yahoo.
        """
        upper = symbol.upper()
        as_of = as_of or datetime.now(timezone.utc)
        if upper in TENCENT_A_SHARE_CODES:
            return self._fetch_tencent(upper, as_of)
        if upper.endswith((".SZ", ".SH", ".BJ")):
            raise MarketDataError(f"{symbol}: A-share symbol has no configured Tencent code")
        return self._fetch_yahoo(upper, as_of)

    def fetch_fx(
        self,
        currency: str,
        *,
        base_currency: str = "USD",
        as_of: datetime | None = None,
    ) -> QuoteObservation:
        """Fetch ``FX:{currency}/{base_currency}``.

        Only a USD base is supported: Yahoo quotes ``CNY=X`` as USDCNY
        (1 USD = X CNY), so the value is inverted before being returned as
        ``price`` (amount of base currency per unit of ``currency``), which is
        exactly what ``PortfolioService._resolve_fx`` expects.
        """
        currency = currency.upper()
        base = base_currency.upper()
        if base != "USD":
            raise MarketDataError(f"fetch_fx currently supports only USD base, got {base}")
        if currency == base:
            raise ValueError("FX observation requires two different currencies")
        as_of = as_of or datetime.now(timezone.utc)
        # Yahoo symbol: "CNY=X" == USDCNY. Price returned is 1 USD in <currency>.
        units_per_usd = self._fetch_yahoo_price(f"{currency}=X", as_of)
        if not math.isfinite(1.0 / units_per_usd):
            raise MarketDataError(f"invalid inverse FX price for {currency}")
        return QuoteObservation(
            symbol=f"FX:{currency}/{base}",
            price=1.0 / units_per_usd,
            currency=base,
            as_of=as_of,
            source="yahoo_chart",
            source_ref=f"yahoo_chart:{currency}=X",
        )

    def refresh_portfolio(
        self,
        symbols: list[str],
        *,
        fx_pairs: list[tuple[str, str]] | None = None,
        as_of: datetime | None = None,
    ) -> RefreshReport:
        """Fetch quotes for many symbols, isolating per-symbol failures."""
        as_of = as_of or datetime.now(timezone.utc)
        observed: list[QuoteObservation] = []
        errors: list[str] = []
        limited: set[str] = set()

        def pull(provider: str, label: str, fetch: Callable[[], QuoteObservation]) -> None:
            if provider in limited:
                errors.append(f"{label}: skipped after {provider} HTTP 429")
                return
            try:
                observed.append(fetch())
            except _RateLimited as exc:
                limited.add(provider)
                errors.append(f"{label}: {exc}")
            except Exception as exc:
                errors.append(f"{label}: {type(exc).__name__}: {exc}")

        # Pool only within a refresh. An injected session belongs to its caller.
        with (nullcontext(self.session) if self.session is not None else requests.Session()) as session:
            client = replace(self, session=session)
            for symbol in dict.fromkeys(s.upper() for s in symbols):
                if not symbol.startswith("CASH_"):
                    provider = "Tencent" if symbol in TENCENT_A_SHARE_CODES else "Yahoo"
                    pull(provider, symbol, partial(client.fetch_quote, symbol, as_of=as_of))
            for currency, base in dict.fromkeys((c.upper(), b.upper()) for c, b in fx_pairs or []):
                fetch = partial(client.fetch_fx, currency, base_currency=base, as_of=as_of)
                pull("Yahoo", f"FX:{currency}/{base}", fetch)
        return RefreshReport(observed=observed, errors=errors, as_of=as_of)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _fetch_yahoo(self, symbol: str, as_of: datetime) -> QuoteObservation:
        price = self._fetch_yahoo_price(symbol, as_of)
        return QuoteObservation(
            symbol=symbol,
            price=price,
            currency="USD",
            as_of=as_of,
            source="yahoo_chart",
            source_ref=f"yahoo_chart:{symbol}",
        )

    def _fetch_yahoo_price(self, symbol: str, as_of: datetime) -> float:
        response = self._get(YAHOO_CHART_URL.format(symbol=symbol))
        try:
            chart = response.json()["chart"]
            if chart.get("error"):
                raise MarketDataError(f"Yahoo returned an error for {symbol}")
            meta = chart["result"][0]["meta"]
            value = meta["regularMarketPrice"]
            if isinstance(value, bool) or isinstance(meta["regularMarketTime"], bool):
                raise ValueError
            price = float(value)
            timestamp = datetime.fromtimestamp(meta["regularMarketTime"], timezone.utc)
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError, OSError) as exc:
            raise MarketDataError(f"cannot parse Yahoo response for {symbol}") from exc
        # Yahoo may expand CNY=X to USDCNY=X. Never label another market as USD.
        fx = symbol.endswith("=X")
        aliases = {symbol, f"USD{symbol}"} if fx else {symbol}
        expected_currency = symbol[:-2] if fx else "USD"
        if meta.get("symbol", symbol) not in aliases or meta.get("currency", expected_currency) != expected_currency:
            raise MarketDataError(f"unexpected Yahoo symbol or currency for {symbol}")
        self._validate_price(symbol, price, timestamp, as_of)
        return price

    def _validate_price(self, symbol: str, price: float, timestamp: datetime, as_of: datetime) -> None:
        if not math.isfinite(price) or price <= 0:
            raise MarketDataError(f"invalid price for {symbol}")
        if as_of - timestamp > timedelta(days=self.stale_after_days):
            raise MarketDataError(f"stale market data for {symbol}: {timestamp.isoformat()}")

    def _fetch_tencent(self, symbol: str, as_of: datetime) -> QuoteObservation:
        code = TENCENT_A_SHARE_CODES[symbol]
        response = self._get(TENCENT_QUOTE_URL.format(code=code))
        try:
            prefix, _, payload = response.text.strip().removesuffix(";").partition('="')
            if prefix != f"v_{code}" or not payload.endswith('"'):
                raise ValueError
            fields = payload[:-1].split("~")
            if fields[2] != code[2:]:
                raise ValueError
            price = float(fields[3])
            timestamp = datetime.strptime(fields[30], "%Y%m%d%H%M%S").replace(tzinfo=timezone(timedelta(hours=8)))
        except (ValueError, IndexError) as exc:
            raise MarketDataError(f"cannot parse Tencent response for {symbol}") from exc
        self._validate_price(symbol, price, timestamp, as_of)
        return QuoteObservation(
            symbol=symbol,
            price=price,
            currency="CNY",
            as_of=as_of,
            source="tencent_qt",
            source_ref=f"tencent_qt:{code}",
        )

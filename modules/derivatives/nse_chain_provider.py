"""NSE option-chain provider with browser-like session warm-up.

The provider is intentionally isolated behind :class:`BaseOptionChainProvider`
so Phase 17 broker adapters (Kotak Neo / Dhan / FYERS) can be dropped in
without touching analytics or React components.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from typing import Any

import httpx
from pydantic import BaseModel, Field

from core.contracts import OptionContractSnapshot, utc_now

NSE_HOME_URL = "https://www.nseindia.com"
NSE_OPTION_CHAIN_URL = "https://www.nseindia.com/option-chain"

NSE_HEADERS: dict[str, str] = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": NSE_OPTION_CHAIN_URL,
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Connection": "keep-alive",
}

INDEX_SYMBOLS = frozenset(
    {
        "NIFTY",
        "BANKNIFTY",
        "FINNIFTY",
        "MIDCPNIFTY",
        "NIFTYNXT50",
        "SENSEX",
        "BANKEX",
    }
)


class NSEOptionChainUnavailable(RuntimeError):
    """Raised when NSE rejects or times out an option-chain request."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class OptionChainFetchResult(BaseModel):
    """Normalized result returned by every option-chain provider adapter."""

    underlying: str
    expiry: date | None = None
    spot: float = 0.0
    contracts: list[OptionContractSnapshot] = Field(default_factory=list)
    available_expiries: list[date] = Field(default_factory=list)
    price_change: dict[str, float] = Field(default_factory=dict)
    source: str = "nse"
    delayed: bool = True
    fetched_at: datetime = Field(default_factory=utc_now)


class BaseOptionChainProvider(ABC):
    """Provider contract consumed by :class:`IndiaDerivativesService`."""

    @abstractmethod
    async def fetch_chain(
        self,
        underlying: str,
        expiry: date | str | None = None,
    ) -> OptionChainFetchResult:
        """Fetch a normalized option chain for ``underlying``."""

    async def get_option_chain(
        self,
        underlying: str,
        expiry: date | str | None = None,
    ) -> OptionChainFetchResult:
        """Alias kept for callers that mirror the service method name."""
        return await self.fetch_chain(underlying, expiry)

    async def fetch_option_chain(
        self,
        underlying: str,
        expiry: date | str | None = None,
    ) -> OptionChainFetchResult:
        """Alias kept for descriptive provider call sites."""
        return await self.fetch_chain(underlying, expiry)


def _normalize_underlying(underlying: str) -> tuple[str, str]:
    raw = str(underlying).strip()
    if not raw:
        raise ValueError("underlying must be a non-empty canonical id")
    if ":" in raw:
        venue, symbol = raw.split(":", 1)
        venue = venue.strip().upper() or "NFO"
        symbol = symbol.strip().upper()
    else:
        venue = "NFO"
        symbol = raw.upper()
    if not symbol:
        raise ValueError("underlying symbol must not be empty")
    return f"{venue}:{symbol}", symbol


def _parse_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%d-%b-%Y", "%d-%b-%y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text or text in {"-", "--", "NA", "N/A"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _canonical_strike(strike: float) -> str:
    return f"{strike:.2f}".rstrip("0").rstrip(".")


class NSEOptionChainProvider(BaseOptionChainProvider):
    """Async NSE option-chain fetcher with cookie warm-up and v3 fallback."""

    def __init__(
        self,
        *,
        base_url: str = NSE_HOME_URL,
        timeout: float = 10.0,
        client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self._client = client
        self._transport = transport

    @asynccontextmanager
    async def _client_context(self) -> AsyncIterator[httpx.AsyncClient]:
        if self._client is not None:
            yield self._client
            return
        kwargs: dict[str, Any] = {
            "timeout": self.timeout,
            "follow_redirects": True,
            "headers": NSE_HEADERS,
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        async with httpx.AsyncClient(**kwargs) as client:
            yield client

    async def _warm_up(self, client: httpx.AsyncClient) -> None:
        """Prime NSE session cookies before hitting JSON endpoints."""
        for url in (self.base_url, f"{self.base_url}/option-chain"):
            try:
                response = await client.get(url, headers=NSE_HEADERS)
            except httpx.TimeoutException as exc:
                raise NSEOptionChainUnavailable(
                    f"NSE session warm-up timed out on {url}."
                ) from exc
            except httpx.HTTPError as exc:
                raise NSEOptionChainUnavailable(
                    f"NSE session warm-up failed on {url} ({type(exc).__name__})."
                ) from exc
            if response.status_code in {401, 403}:
                raise NSEOptionChainUnavailable(
                    f"NSE session warm-up rejected with HTTP {response.status_code}.",
                    status_code=response.status_code,
                )

    def _candidate_paths(self, symbol: str) -> list[str]:
        if symbol in INDEX_SYMBOLS:
            return [
                f"/api/option-chain-indices?symbol={symbol}",
                f"/api/option-chain-v3?type=Indices&symbol={symbol}",
            ]
        return [
            f"/api/option-chain-equities?symbol={symbol}",
            f"/api/option-chain-v3?type=Equity&symbol={symbol}",
        ]

    async def _fetch_payload(
        self,
        client: httpx.AsyncClient,
        symbol: str,
    ) -> dict[str, Any]:
        errors: list[str] = []
        last_status: int | None = None
        for path in self._candidate_paths(symbol):
            url = f"{self.base_url}{path}"
            try:
                response = await client.get(url, headers=NSE_HEADERS)
            except httpx.TimeoutException:
                errors.append(f"timeout on {path}")
                continue
            except httpx.HTTPError as exc:
                errors.append(f"{type(exc).__name__} on {path}")
                continue

            if response.status_code in {401, 403}:
                last_status = response.status_code
                errors.append(f"HTTP {response.status_code} on {path}")
                continue
            if response.status_code >= 400:
                last_status = response.status_code
                errors.append(f"HTTP {response.status_code} on {path}")
                continue
            try:
                payload = response.json()
            except ValueError:
                errors.append(f"invalid JSON on {path}")
                continue
            if isinstance(payload, dict):
                return payload
            errors.append(f"unexpected JSON shape on {path}")

        detail = "; ".join(errors) or "no NSE option-chain endpoint succeeded"
        raise NSEOptionChainUnavailable(
            f"NSE option-chain request failed ({detail}).",
            status_code=last_status,
        )

    async def fetch_chain(
        self,
        underlying: str,
        expiry: date | str | None = None,
    ) -> OptionChainFetchResult:
        canonical, symbol = _normalize_underlying(underlying)
        target_expiry = _parse_date(expiry) if expiry is not None else None
        async with self._client_context() as client:
            await self._warm_up(client)
            payload = await self._fetch_payload(client, symbol)
        return self.normalize_payload(
            payload,
            canonical,
            expiry=target_expiry,
            fetched_at=utc_now(),
        )

    def normalize_payload(
        self,
        payload: dict[str, Any],
        underlying: str,
        *,
        expiry: date | str | None = None,
        fetched_at: datetime | None = None,
    ) -> OptionChainFetchResult:
        """Normalize raw NSE JSON (indices, equities, or v3 shape)."""
        canonical, symbol = _normalize_underlying(underlying)
        requested_expiry = _parse_date(expiry) if expiry is not None else None
        moment = fetched_at or utc_now()
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        else:
            moment = moment.astimezone(UTC)

        records_root = payload.get("records")
        filtered_root = payload.get("filtered")
        root: dict[str, Any] = {}
        if isinstance(records_root, dict):
            root = records_root
        elif isinstance(filtered_root, dict):
            root = filtered_root
        elif isinstance(payload, dict):
            root = payload

        raw_data = root.get("data") or payload.get("data") or []
        if not isinstance(raw_data, list):
            raw_data = []

        expiry_dates: set[date] = set()
        for raw_expiry in root.get("expiryDates") or payload.get("expiryDates") or []:
            parsed = _parse_date(raw_expiry)
            if parsed is not None:
                expiry_dates.add(parsed)

        parsed_records: list[tuple[date, float, dict[str, Any]]] = []
        for raw_record in raw_data:
            if not isinstance(raw_record, dict):
                continue
            record_expiry = _parse_date(
                raw_record.get("expiryDate") or raw_record.get("expiry")
            )
            strike = _as_float(raw_record.get("strikePrice"))
            if record_expiry is None or strike is None or strike <= 0:
                continue
            expiry_dates.add(record_expiry)
            parsed_records.append((record_expiry, strike, raw_record))

        available = sorted(expiry_dates)
        target = requested_expiry
        if target is None:
            target = available[0] if available else None
        if target is None:
            raise NSEOptionChainUnavailable(
                f"NSE returned no option-chain expiries for {canonical}."
            )

        selected = [
            item for item in parsed_records if item[0] == target
        ]
        if not selected:
            raise NSEOptionChainUnavailable(
                f"NSE returned no contracts for {canonical} expiry {target.isoformat()}."
            )

        contracts: list[OptionContractSnapshot] = []
        price_change: dict[str, float] = {}
        for record_expiry, strike, record in selected:
            for option_type in ("CE", "PE"):
                side = record.get(option_type)
                if not isinstance(side, dict):
                    continue
                ltp = _as_float(side.get("lastPrice"))
                if ltp is None:
                    ltp = _as_float(side.get("ltp"))
                oi = _as_float(side.get("openInterest"))
                oi_change = _as_float(side.get("changeinOpenInterest"))
                if oi_change is None:
                    oi_change = _as_float(side.get("changeInOpenInterest"))
                volume = _as_float(side.get("totalTradedVolume"))
                if volume is None:
                    volume = _as_float(side.get("volume"))
                iv_pct = _as_float(side.get("impliedVolatility"))
                iv = iv_pct / 100.0 if iv_pct is not None else None
                change = _as_float(side.get("change"))
                if change is None:
                    change = _as_float(side.get("pchange"))
                bid = _as_float(side.get("bidprice"))
                if bid is None:
                    bid = _as_float(side.get("bid"))
                ask = _as_float(side.get("askPrice"))
                if ask is None:
                    ask = _as_float(side.get("ask"))

                canonical_id = (
                    f"{canonical.split(':', 1)[0]}:{symbol}-"
                    f"{record_expiry:%Y%m%d}-{_canonical_strike(strike)}-{option_type}"
                )
                contract = OptionContractSnapshot(
                    canonical_id=canonical_id,
                    underlying=canonical,
                    expiry=record_expiry,
                    strike=strike,
                    option_type=option_type,
                    ltp=ltp,
                    bid=bid,
                    ask=ask,
                    volume=volume,
                    open_interest=oi,
                    iv=iv,
                    price_change=change,
                    oi_change=oi_change,
                    timestamp=moment,
                )
                contracts.append(contract)
                if change is not None:
                    price_change[canonical_id] = change

        spot = _as_float(payload.get("underlyingValue"))
        if spot is None:
            spot = _as_float(root.get("underlyingValue"))
        if spot is None and isinstance(filtered_root, dict):
            spot = _as_float(filtered_root.get("underlyingValue"))
        if spot is None or spot <= 0:
            spot = self._fallback_spot(contracts)

        return OptionChainFetchResult(
            underlying=canonical,
            expiry=target,
            spot=spot,
            contracts=contracts,
            available_expiries=available,
            price_change=price_change,
            source="nse",
            delayed=True,
            fetched_at=moment,
        )

    @staticmethod
    def _fallback_spot(contracts: list[OptionContractSnapshot]) -> float:
        if not contracts:
            return 0.0
        strikes = sorted({contract.strike for contract in contracts})
        middle = len(strikes) // 2
        if len(strikes) % 2 == 1:
            return float(strikes[middle])
        return (float(strikes[middle - 1]) + float(strikes[middle])) / 2.0


__all__ = [
    "BaseOptionChainProvider",
    "NSEOptionChainProvider",
    "NSEOptionChainUnavailable",
    "OptionChainFetchResult",
]

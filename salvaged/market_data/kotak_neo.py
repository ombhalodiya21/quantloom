import time

import httpx

from .base import (
    LiveTick,
    MarketDataProvider,
    OHLCVBar,
    ProviderNotConfiguredError,
    normalize_utc_timestamp,
)

_KOTAK_NEO_BASE = "https://gw-napi.kotaksecurities.com"


class KotakNeoDataProvider(MarketDataProvider):
    """Indian NSE/BSE/NFO quotes and historical snapshots via BYOK Kotak Neo credentials."""

    name = "kotak_neo"
    label = "Kotak Neo"

    def __init__(
        self,
        consumer_key: str = "",
        access_token: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._consumer_key = consumer_key.strip()
        self._access_token = access_token.strip()
        self._transport = transport

    def is_configured(self) -> bool:
        return bool(self._consumer_key and self._access_token)

    def status_badge(self) -> str | None:
        return None if self.is_configured() else "Connect Kotak Neo"

    def _headers(self) -> dict[str, str]:
        if not self.is_configured():
            raise ProviderNotConfiguredError(
                "Kotak Neo credentials are not configured (Connect Kotak Neo).",
            )
        return {
            "Authorization": f"Bearer {self._access_token}",
            "ConsumerKey": self._consumer_key,
            "Accept": "application/json",
        }

    def _client(self) -> httpx.AsyncClient:
        transport = self._transport or httpx.AsyncHTTPTransport(local_address="0.0.0.0")
        return httpx.AsyncClient(timeout=10.0, transport=transport)

    async def get_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 200,
    ) -> list[OHLCVBar]:
        headers = self._headers()
        clean_symbol = symbol.strip().upper().replace(".NS", "").replace(".BO", "")
        async with self._client() as client:
            response = await client.get(
                f"{_KOTAK_NEO_BASE}/Orders/2.0/quick/history",
                headers=headers,
                params={"symbol": clean_symbol, "interval": timeframe, "limit": limit},
            )
            response.raise_for_status()
            payload = response.json()

        bars: list[OHLCVBar] = []
        for row in payload.get("data", []) or []:
            raw_ts = row.get("timestamp", row.get("time", int(time.time())))
            bars.append(
                OHLCVBar(
                    timestamp=normalize_utc_timestamp(raw_ts, default_tz="Asia/Kolkata"),
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=max(0.0, float(row.get("volume", 0.0))),
                )
            )
        return bars

    async def get_quote(self, symbol: str) -> LiveTick:
        headers = self._headers()
        clean_symbol = symbol.strip().upper().replace(".NS", "").replace(".BO", "")
        async with self._client() as client:
            response = await client.get(
                f"{_KOTAK_NEO_BASE}/apim/quotes/1.0/quotes/neosymbol/nse_cm|{clean_symbol}/all",
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()

        record = payload[0] if isinstance(payload, list) and payload else payload
        ltp = float(record.get("ltp") or record.get("last_price") or 0.0)
        change_pct = float(record.get("per_change") or record.get("change_pct") or 0.0)
        depth = record.get("depth") or {}
        bids = depth.get("buy") or []
        asks = depth.get("sell") or []
        bid = float(bids[0]["price"]) if bids else ltp
        ask = float(asks[0]["price"]) if asks else ltp

        return LiveTick(
            symbol=symbol.strip().upper(),
            price=ltp,
            bid=bid,
            ask=ask,
            change_pct=round(change_pct, 4),
            timestamp=int(time.time()),
            source=self.name,
        )

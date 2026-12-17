import time
from datetime import UTC, datetime, timedelta

import httpx

from .base import (
    LiveTick,
    MarketDataProvider,
    OHLCVBar,
    ProviderNotConfiguredError,
    normalize_utc_timestamp,
)

_TIMEFRAME_MAP: dict[str, str] = {
    "1m": "1Min",
    "5m": "5Min",
    "15m": "15Min",
    "1h": "1Hour",
    "1d": "1Day",
}

_ALPACA_DATA_BASE = "https://data.alpaca.markets/v2"
ALPACA_IEX_WS_URL = "wss://stream.data.alpaca.markets/v2/iex"


def _parse_iso_epoch(raw: str) -> int:
    return normalize_utc_timestamp(raw, default_tz="America/New_York")


class AlpacaProvider(MarketDataProvider):
    """US stocks & ETFs historical bars and IEX quotes using BYOK Alpaca keys."""

    name = "alpaca"
    label = "Alpaca IEX"

    def __init__(
        self,
        api_key: str = "",
        api_secret: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._api_secret = api_secret.strip()
        self._transport = transport

    def is_configured(self) -> bool:
        return bool(self._api_key and self._api_secret)

    def status_badge(self) -> str | None:
        return None if self.is_configured() else "Connect Alpaca"

    def _headers(self) -> dict[str, str]:
        if not self.is_configured():
            raise ProviderNotConfiguredError("Alpaca API key and secret are not configured.")
        return {
            "APCA-API-KEY-ID": self._api_key,
            "APCA-API-SECRET-KEY": self._api_secret,
        }

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=10.0, transport=self._transport)

    async def get_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 200,
    ) -> list[OHLCVBar]:
        headers = self._headers()
        tf = _TIMEFRAME_MAP.get(timeframe, "1Hour")
        clean_symbol = symbol.strip().upper()
        start = (datetime.now(UTC) - timedelta(days=90 if timeframe == "1d" else 14)).isoformat()

        async with self._client() as client:
            response = await client.get(
                f"{_ALPACA_DATA_BASE}/stocks/{clean_symbol}/bars",
                headers=headers,
                params={
                    "timeframe": tf,
                    "start": start,
                    "limit": min(max(limit, 1), 1000),
                    "feed": "iex",
                },
            )
            response.raise_for_status()
            payload = response.json()

        bars: list[OHLCVBar] = []
        for row in payload.get("bars", []) or []:
            bars.append(
                OHLCVBar(
                    timestamp=_parse_iso_epoch(str(row["t"])),
                    open=float(row["o"]),
                    high=float(row["h"]),
                    low=float(row["l"]),
                    close=float(row["c"]),
                    volume=max(0.0, float(row.get("v", 0.0))),
                )
            )
        return bars

    async def get_quote(self, symbol: str) -> LiveTick:
        headers = self._headers()
        clean_symbol = symbol.strip().upper()
        async with self._client() as client:
            response = await client.get(
                f"{_ALPACA_DATA_BASE}/stocks/{clean_symbol}/snapshot",
                headers=headers,
                params={"feed": "iex"},
            )
            response.raise_for_status()
            snap = response.json()

        latest_trade = snap.get("latestTrade") or {}
        latest_quote = snap.get("latestQuote") or {}
        daily_bar = snap.get("dailyBar") or {}
        prev_bar = snap.get("prevDailyBar") or {}

        price = float(latest_trade.get("p") or daily_bar.get("c") or 0.0)
        bid = float(latest_quote["bp"]) if latest_quote.get("bp") else None
        ask = float(latest_quote["ap"]) if latest_quote.get("ap") else None
        prev_close = float(prev_bar.get("c") or 0.0)
        change_pct = ((price - prev_close) / prev_close) * 100.0 if prev_close > 0 else 0.0
        raw_time = latest_trade.get("t") or latest_quote.get("t")
        stamp = _parse_iso_epoch(str(raw_time)) if raw_time else int(time.time())

        return LiveTick(
            symbol=clean_symbol,
            price=price,
            bid=bid,
            ask=ask,
            change_pct=round(change_pct, 4),
            timestamp=stamp,
            source=self.name,
        )

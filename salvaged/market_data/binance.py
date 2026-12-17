import asyncio
import contextlib
import json
import time
from collections.abc import Awaitable, Callable

import httpx
import websockets

from .base import LiveTick, MarketDataProvider, OHLCVBar

_TIMEFRAME_MAP: dict[str, str] = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "1h": "1h",
    "1d": "1d",
}

_BINANCE_REST_BASE = "https://api.binance.com/api/v3"
_BINANCE_WS_BASE = "wss://stream.binance.com:9443/ws"
_PING_INTERVAL_SECONDS = 20
_MAX_WS_SESSION_SECONDS = 23 * 3600  # Reconnect cleanly before Binance 24h limit


def normalize_binance_symbol(symbol: str) -> str:
    cleaned = symbol.strip().upper().replace("/", "").replace("-", "")
    if cleaned.endswith("USD") and not cleaned.endswith("USDT"):
        return f"{cleaned}T"
    return cleaned


class BinanceProvider(MarketDataProvider):
    """Public Binance REST klines and 20s ping/pong WebSocket stream provider."""

    name = "binance"
    label = "Binance Spot"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=10.0, transport=self._transport)

    async def get_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 200,
    ) -> list[OHLCVBar]:
        interval = _TIMEFRAME_MAP.get(timeframe, "1h")
        pair = normalize_binance_symbol(symbol)
        async with self._client() as client:
            response = await client.get(
                f"{_BINANCE_REST_BASE}/klines",
                params={"symbol": pair, "interval": interval, "limit": min(max(limit, 1), 1000)},
            )
            response.raise_for_status()
            rows = response.json()

        bars: list[OHLCVBar] = []
        for row in rows:
            bars.append(
                OHLCVBar(
                    timestamp=int(row[0] // 1000),
                    open=float(row[1]),
                    high=float(row[2]),
                    low=float(row[3]),
                    close=float(row[4]),
                    volume=max(0.0, float(row[5])),
                )
            )
        return bars

    async def get_quote(self, symbol: str) -> LiveTick:
        pair = normalize_binance_symbol(symbol)
        async with self._client() as client:
            response = await client.get(
                f"{_BINANCE_REST_BASE}/ticker/24hr",
                params={"symbol": pair},
            )
            response.raise_for_status()
            data = response.json()

        price = float(data["lastPrice"])
        bid = float(data["bidPrice"]) if data.get("bidPrice") else price
        ask = float(data["askPrice"]) if data.get("askPrice") else price
        change_pct = float(data.get("priceChangePercent", 0.0))
        stamp = int(data.get("closeTime", int(time.time() * 1000)) // 1000)

        return LiveTick(
            symbol=pair,
            price=price,
            bid=bid,
            ask=ask,
            change_pct=round(change_pct, 4),
            timestamp=stamp,
            source=self.name,
        )

    async def stream_quotes(
        self,
        symbols: list[str],
        on_tick: Callable[[LiveTick], Awaitable[None]],
        stop_event: asyncio.Event,
    ) -> None:
        """Connect to Binance WS with 20s ping/pong and pre-24h automatic reconnect."""
        pairs = [normalize_binance_symbol(sym) for sym in symbols if sym.strip()]
        if not pairs:
            return

        streams = [f"{pair.lower()}@miniTicker" for pair in pairs]
        backoff = 1.0

        while not stop_event.is_set():
            session_start = time.monotonic()
            try:
                async with websockets.connect(
                    _BINANCE_WS_BASE,
                    ping_interval=_PING_INTERVAL_SECONDS,
                    ping_timeout=_PING_INTERVAL_SECONDS,
                    close_timeout=5,
                    proxy=None,
                ) as ws:
                    subscribe_msg = {
                        "method": "SUBSCRIBE",
                        "params": streams,
                        "id": 1,
                    }
                    await ws.send(json.dumps(subscribe_msg))
                    backoff = 1.0

                    async def _keepalive_ping(started_at: float = session_start) -> None:
                        while not stop_event.is_set():
                            await asyncio.sleep(_PING_INTERVAL_SECONDS)
                            if (time.monotonic() - started_at) >= _MAX_WS_SESSION_SECONDS:
                                await ws.close(code=1000, reason="Scheduled pre-24h reconnect")
                                return
                            pong_waiter = await ws.ping()
                            await asyncio.wait_for(pong_waiter, timeout=_PING_INTERVAL_SECONDS)

                    ping_task = asyncio.create_task(_keepalive_ping())
                    try:
                        while not stop_event.is_set():
                            raw = await asyncio.wait_for(ws.recv(), timeout=30.0)
                            payload = json.loads(raw)
                            if not isinstance(payload, dict) or "c" not in payload:
                                continue
                            close_px = float(payload["c"])
                            open_px = float(payload.get("o", close_px) or close_px)
                            change_pct = (
                                ((close_px - open_px) / open_px) * 100.0 if open_px > 0 else 0.0
                            )
                            tick = LiveTick(
                                symbol=str(payload["s"]).upper(),
                                price=close_px,
                                bid=close_px,
                                ask=close_px,
                                change_pct=round(change_pct, 4),
                                timestamp=int(payload.get("E", int(time.time() * 1000)) // 1000),
                                source=self.name,
                            )
                            await on_tick(tick)
                    finally:
                        ping_task.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await ping_task
            except Exception:
                if stop_event.is_set():
                    break
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)

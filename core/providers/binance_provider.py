"""Binance public market-data provider (zero API keys) and kline WebSocket stream."""

from __future__ import annotations

import asyncio
import json
import math
from datetime import UTC, datetime
from typing import Any

import ccxt
import websockets

from core.contracts import Instrument, OHLCVBar, utc_now
from core.providers.base import (
    BaseFeedProvider,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from core.registry import get_default_registry
from core.ws_hub import MarketWebSocketHub

BINANCE_WS_BASE = "wss://stream.binance.com:9443/ws"
STREAM_INTERVAL = "1m"
SUPPORTED_TIMEFRAMES = frozenset({"1m", "5m", "15m", "1h", "1d"})

_QUOTE_ASSETS = ("USDT", "USDC", "FDUSD", "BUSD", "BTC", "ETH", "BNB")

_CCXT_RATE_LIMIT_ERRORS: tuple[type[BaseException], ...] = tuple(
    cls
    for name in ("RateLimitExceeded", "DDoSProtection")
    if isinstance((cls := getattr(ccxt, name, None)), type)
    and issubclass(cls, BaseException)
)


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _is_rate_limit_error(exc: BaseException) -> bool:
    if _CCXT_RATE_LIMIT_ERRORS and isinstance(exc, _CCXT_RATE_LIMIT_ERRORS):
        return True
    for attr in ("status_code", "status", "code"):
        if getattr(exc, attr, None) == 429:
            return True
    message = str(exc).lower()
    return (
        "429" in message
        or "too many requests" in message
        or "rate limit" in message
        or "rate limited" in message
    )


def _canonical_to_binance_symbol(canonical_id: str) -> str:
    mapped = get_default_registry().provider_symbol(canonical_id, "binance")
    if mapped:
        return mapped
    raw = canonical_id.split(":", 1)[-1].strip().upper().replace("/", "")
    for quote in _QUOTE_ASSETS:
        if raw.endswith(quote) and len(raw) > len(quote):
            return f"{raw[: -len(quote)]}/{quote}"
    return raw


def _binance_symbol_for_instrument(instrument: Instrument) -> str:
    mapped = get_default_registry().provider_symbol(instrument.canonical_id, "binance")
    if mapped:
        return mapped
    raw = instrument.symbol.strip().upper()
    if "/" in raw:
        return raw
    for quote in _QUOTE_ASSETS:
        if raw.endswith(quote) and len(raw) > len(quote):
            return f"{raw[: -len(quote)]}/{quote}"
    return raw


def _parse_kline_message(raw: str | bytes) -> dict[str, Any] | None:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    kline = data.get("k")
    if not isinstance(kline, dict):
        return None
    close = _to_float(kline.get("c"))
    if close is None:
        return None
    open_price = _to_float(kline.get("o"))
    if open_price is None:
        open_price = close
    high = _to_float(kline.get("h"))
    if high is None:
        high = max(open_price, close)
    low = _to_float(kline.get("l"))
    if low is None:
        low = min(open_price, close)
    volume = _to_float(kline.get("v")) or 0.0
    event_ts = kline.get("t")
    if event_ts is None:
        event_ts = data.get("E")
    try:
        timestamp = (
            int(float(event_ts) / 1000.0)
            if event_ts is not None
            else int(utc_now().timestamp())
        )
    except (TypeError, ValueError):
        timestamp = int(utc_now().timestamp())
    change_pct = ((close - open_price) / open_price * 100.0) if open_price else 0.0
    return {
        "price": close,
        "open": open_price,
        "high": max(high, open_price, close, low),
        "low": min(low, open_price, close, high),
        "volume": max(0.0, volume),
        "change_pct": round(change_pct, 4),
        "timestamp": timestamp,
        "symbol": str(kline.get("s") or data.get("s") or ""),
        "interval": str(kline.get("i") or STREAM_INTERVAL),
        "is_closed": bool(kline.get("x", False)),
        "source": "binance",
    }


async def _receive_or_stop(ws: Any, stop_event: asyncio.Event) -> str | None:
    """Wait for the next WebSocket message or the stop event, whichever is first."""
    recv_task = asyncio.create_task(ws.recv())
    stop_task = asyncio.create_task(stop_event.wait())
    try:
        done, pending = await asyncio.wait(
            {recv_task, stop_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        if stop_task in done:
            return None
        return recv_task.result()
    finally:
        for task in (recv_task, stop_task):
            if not task.done():
                task.cancel()


class BinancePublicProvider(BaseFeedProvider):
    """Public Binance spot provider using CCXT with rate limiting enabled."""

    name = "binance"
    tier = "free"
    freshness = "live"

    def __init__(
        self,
        *,
        max_retries: int = 2,
        backoff_base_sec: float = 0.25,
    ) -> None:
        self.max_retries = max(0, int(max_retries))
        self.backoff_base_sec = max(0.0, float(backoff_base_sec))
        self._exchange: Any | None = None

    def _get_exchange(self) -> Any:
        if self._exchange is None:
            # Public endpoints only: zero API keys, built-in CCXT rate limiter.
            self._exchange = ccxt.binance({"enableRateLimit": True})
        return self._exchange

    def _fetch_ohlcv_sync(
        self, symbol: str, timeframe: str, limit: int
    ) -> list[list[Any]]:
        exchange = self._get_exchange()
        result = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
        return list(result or [])

    def _fetch_ticker_sync(self, symbol: str) -> dict[str, Any]:
        exchange = self._get_exchange()
        result = exchange.fetch_ticker(symbol)
        return dict(result or {})

    async def _call_with_retries(
        self, func: Any, *args: Any, **kwargs: Any
    ) -> Any:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return await asyncio.to_thread(func, *args, **kwargs)
            except Exception as exc:
                if _is_rate_limit_error(exc):
                    raise ProviderRateLimitError(
                        "Binance public API rate limit exceeded."
                    ) from exc
                last_error = exc
                if attempt >= self.max_retries:
                    break
                if self.backoff_base_sec:
                    await asyncio.sleep(self.backoff_base_sec * (2**attempt))
        raise ProviderUnavailableError(
            "Unable to fetch data from Binance public API."
        ) from last_error

    async def fetch_ohlcv(
        self, instrument: Instrument, timeframe: str, limit: int = 300
    ) -> list[OHLCVBar]:
        if timeframe not in SUPPORTED_TIMEFRAMES:
            raise ValueError(f"Unsupported timeframe for Binance: {timeframe}")
        if limit <= 0:
            return []

        symbol = _binance_symbol_for_instrument(instrument)
        rows = await self._call_with_retries(
            self._fetch_ohlcv_sync, symbol, timeframe, limit
        )
        bars: list[OHLCVBar] = []
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) < 6:
                continue
            timestamp_ms = _to_float(row[0])
            open_price = _to_float(row[1])
            high_price = _to_float(row[2])
            low_price = _to_float(row[3])
            close_price = _to_float(row[4])
            volume = _to_float(row[5]) or 0.0
            if None in (
                timestamp_ms,
                open_price,
                high_price,
                low_price,
                close_price,
            ):
                continue
            assert timestamp_ms is not None
            assert open_price is not None
            assert high_price is not None
            assert low_price is not None
            assert close_price is not None
            try:
                timestamp = datetime.fromtimestamp(
                    timestamp_ms / 1000.0, tz=UTC
                )
            except (OverflowError, OSError, ValueError):
                continue
            high = max(high_price, open_price, close_price, low_price)
            low = min(low_price, open_price, close_price, high_price)
            try:
                bars.append(
                    OHLCVBar(
                        canonical_id=instrument.canonical_id,
                        timeframe=timeframe,
                        timestamp=timestamp,
                        open=open_price,
                        high=high,
                        low=low,
                        close=close_price,
                        volume=max(0.0, volume),
                        source=self.name,
                    )
                )
            except ValueError:
                continue

        bars.sort(key=lambda bar: bar.timestamp)
        return bars[-limit:]

    async def fetch_quote(self, instrument: Instrument) -> dict[str, Any]:
        symbol = _binance_symbol_for_instrument(instrument)
        ticker = await self._call_with_retries(self._fetch_ticker_sync, symbol)
        last_price = None
        for key in ("last", "close", "bid", "ask"):
            last_price = _to_float(ticker.get(key))
            if last_price is not None:
                break
        if last_price is None:
            raise ProviderUnavailableError(
                f"No quote data returned by Binance for {symbol}."
            )

        change_pct = _to_float(ticker.get("percentage"))
        if change_pct is None:
            open_price = _to_float(ticker.get("open"))
            change_pct = (
                ((last_price - open_price) / open_price * 100.0)
                if open_price
                else 0.0
            )
        timestamp_ms = _to_float(ticker.get("timestamp"))
        timestamp = (
            int(timestamp_ms / 1000.0)
            if timestamp_ms is not None
            else int(utc_now().timestamp())
        )
        payload: dict[str, Any] = {
            "canonical_id": instrument.canonical_id,
            "symbol": symbol,
            "price": last_price,
            "change_pct": round(change_pct, 4),
            "timestamp": timestamp,
            "source": self.name,
        }
        for key in ("bid", "ask", "high", "low", "baseVolume"):
            value = _to_float(ticker.get(key))
            if value is not None:
                payload["volume" if key == "baseVolume" else key] = value
        return payload


async def stream_kline_to_hub(
    canonical_id: str,
    ws_hub: MarketWebSocketHub,
    stop_event: asyncio.Event,
) -> None:
    """Stream Binance public kline_1m ticks into ``ws_hub`` with reconnect backoff."""
    symbol = _canonical_to_binance_symbol(canonical_id)
    stream_symbol = symbol.replace("/", "").lower()
    url = f"{BINANCE_WS_BASE}/{stream_symbol}@kline_{STREAM_INTERVAL}"
    backoff = 1.0

    while not stop_event.is_set():
        try:
            async with websockets.connect(url) as ws:
                backoff = 1.0
                while not stop_event.is_set():
                    raw = await _receive_or_stop(ws, stop_event)
                    if raw is None:
                        break
                    tick = _parse_kline_message(raw)
                    if tick is not None:
                        await ws_hub.broadcast(canonical_id, tick)
        except asyncio.CancelledError:
            raise
        except Exception:
            if stop_event.is_set():
                break
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=backoff)
            except TimeoutError:
                pass
            backoff = min(backoff * 2.0, 60.0)


__all__ = [
    "BINANCE_WS_BASE",
    "SUPPORTED_TIMEFRAMES",
    "BinancePublicProvider",
    "stream_kline_to_hub",
]

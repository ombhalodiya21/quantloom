import asyncio
import contextlib
import logging
import math
import random
import time
from collections.abc import Awaitable, Callable
from datetime import datetime

from fastapi import WebSocket

logger = logging.getLogger("quantloom.market_data.hub")

from .alpaca import AlpacaProvider
from .base import LiveTick, MarketDataProvider, OHLCVBar, ProviderStatus
from .binance import BinanceProvider
from .finnhub import FinnhubProvider
from .kotak_neo import KotakNeoDataProvider

_TIMEFRAME_SECONDS: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "1d": 86400,
}

_REFERENCE_BASE_PRICES: dict[str, tuple[float, float]] = {
    "BTCUSDT": (96420.0, 2.84),
    "ETHUSDT": (3412.50, 1.92),
    "SOLUSDT": (224.80, 4.15),
    "NVDA": (142.85, 2.41),
    "AAPL": (234.12, 0.84),
    "SPY": (598.40, 0.52),
    "^NSEI": (24618.50, -0.34),
    "RELIANCE.NS": (1312.60, 1.17),
    "TCS.NS": (4188.25, 0.65),
    "EUR/USD": (1.0584, -0.12),
    "GBP/USD": (1.2742, 0.19),
    "USD/JPY": (150.28, 0.41),
    "GC=F": (2684.30, -0.21),
}


def generate_fallback_candles(
    symbol: str,
    timeframe: str = "1h",
    limit: int = 120,
) -> list[OHLCVBar]:
    """Deterministic OHLCV generator used when a BYOK key is unset or upstream is offline."""
    step = _TIMEFRAME_SECONDS.get(timeframe, 3600)
    base_price, _ = _REFERENCE_BASE_PRICES.get(symbol.strip().upper(), (150.0, 0.25))
    now_bucket = (int(time.time()) // step) * step
    price = base_price * 0.96
    bars: list[OHLCVBar] = []

    for idx in range(limit):
        stamp = now_bucket - (limit - 1 - idx) * step
        wave = math.sin(idx * 0.23) * 0.0055 + math.cos(idx * 0.13) * 0.003
        open_px = price
        close_px = max(0.01, open_px * (1.0 + wave + 0.0004))
        high_px = max(open_px, close_px) * (1.0 + abs(math.sin(idx * 0.37)) * 0.0035)
        low_px = min(open_px, close_px) * (1.0 - abs(math.cos(idx * 0.41)) * 0.0035)
        vol = round((800.0 + abs(math.sin(idx * 0.5)) * 1200.0) * (100.0 / max(1.0, base_price)), 2)
        decimals = 4 if base_price < 10 else 2
        bars.append(
            OHLCVBar(
                timestamp=stamp,
                open=round(open_px, decimals),
                high=round(high_px, decimals),
                low=round(low_px, decimals),
                close=round(close_px, decimals),
                volume=max(1.0, vol),
            )
        )
        price = close_px
    return bars


def resolve_provider_name(symbol: str, requested_provider: str = "auto") -> str:
    req = requested_provider.strip().lower()
    if req != "auto":
        return req
    sym = symbol.strip().upper()
    if sym.endswith("USDT") or sym in {"BTC-USD", "ETH-USD", "SOL-USD"}:
        return "binance"
    if (
        sym.endswith(".NS")
        or sym.endswith(".BO")
        or sym.startswith("^NSE")
        or sym.startswith("^BSE")
    ):
        return "kotak_neo"
    if "/" in sym and len(sym) == 7:
        return "finnhub"
    return "alpaca"


class MarketDataRegistry:
    """Manages provider instances, shared candle cache, and multiplexed WS quote fan-out."""

    def __init__(
        self,
        alpaca_key: str = "",
        alpaca_secret: str = "",
        finnhub_key: str = "",
        kotak_consumer_key: str = "",
        kotak_access_token: str = "",
    ) -> None:
        self.providers: dict[str, MarketDataProvider] = {
            "binance": BinanceProvider(),
            "alpaca": AlpacaProvider(api_key=alpaca_key, api_secret=alpaca_secret),
            "finnhub": FinnhubProvider(api_key=finnhub_key),
            "kotak_neo": KotakNeoDataProvider(
                consumer_key=kotak_consumer_key,
                access_token=kotak_access_token,
            ),
        }
        self._candle_cache: dict[tuple[str, str, str], tuple[float, list[OHLCVBar]]] = {}
        self._candle_ttl_seconds = 30.0
        self._clients: dict[WebSocket, set[str]] = {}
        self._tick_listeners: list[Callable[[LiveTick], Awaitable[None]]] = []
        self._listener_symbols: set[str] = set()
        self._last_ticks: dict[str, LiveTick] = {}
        self._last_tick_mono: dict[str, float] = {}
        self._fresh_tick_streak: dict[str, int] = {}
        self._feed_stale_state: dict[str, bool] = {}
        self._lock = asyncio.Lock()
        self._last_prices: dict[str, float] = {
            sym: vals[0] for sym, vals in _REFERENCE_BASE_PRICES.items()
        }
        self._last_changes: dict[str, float] = {
            sym: vals[1] for sym, vals in _REFERENCE_BASE_PRICES.items()
        }
        self._hub_task: asyncio.Task[None] | None = None
        self._binance_task: asyncio.Task[None] | None = None
        self._finnhub_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def provider_statuses(self) -> list[ProviderStatus]:
        return [provider.status() for provider in self.providers.values()]

    async def get_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        provider_name: str = "auto",
        limit: int = 120,
    ) -> tuple[str, list[OHLCVBar], ProviderStatus, bool]:
        resolved_name = resolve_provider_name(symbol, provider_name)
        provider = self.providers.get(resolved_name)
        if provider is None:
            raise ValueError(f"Unsupported provider '{provider_name}'")

        cache_key = (symbol.strip().upper(), timeframe, resolved_name)
        now = time.monotonic()
        cached = self._candle_cache.get(cache_key)
        if cached and now < cached[0]:
            return resolved_name, cached[1], provider.status(), False

        used_fallback = False
        bars: list[OHLCVBar] = []
        if provider.is_configured():
            try:
                bars = await provider.get_candles(symbol, timeframe=timeframe, limit=limit)
            except Exception:
                bars = []

        if not bars:
            used_fallback = True
            bars = generate_fallback_candles(symbol, timeframe=timeframe, limit=limit)

        self._candle_cache[cache_key] = (now + self._candle_ttl_seconds, bars)
        return resolved_name, bars, provider.status(), used_fallback

    async def register_client(self, ws: WebSocket, symbols: set[str]) -> None:
        normalized = {sym.strip().upper() for sym in symbols if sym.strip()}
        async with self._lock:
            self._clients[ws] = normalized
            self._ensure_hub_running()

        # Emit an immediate snapshot tick for subscribed symbols so UI charts update at once
        target_symbols = sorted(normalized) if normalized else ["BTCUSDT"]
        for sym in target_symbols[:6]:
            tick = await self._poll_or_simulate_symbol(sym)
            try:
                await ws.send_json(tick.model_dump())
            except Exception:
                await self.unregister_client(ws)
                return

    async def update_client_symbols(
        self,
        ws: WebSocket,
        add: set[str] | None = None,
        remove: set[str] | None = None,
    ) -> None:
        async with self._lock:
            current = self._clients.get(ws)
            if current is None:
                return
            if add:
                current.update(sym.strip().upper() for sym in add if sym.strip())
            if remove:
                current.difference_update(sym.strip().upper() for sym in remove if sym.strip())

    async def unregister_client(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.pop(ws, None)
            if not self._clients and not self._tick_listeners:
                await self._stop_hub_locked()

    async def add_tick_listener(
        self,
        listener: Callable[[LiveTick], Awaitable[None]],
        symbols: set[str] | None = None,
    ) -> None:
        async with self._lock:
            if listener not in self._tick_listeners:
                self._tick_listeners.append(listener)
            if symbols:
                self._listener_symbols.update(sym.strip().upper() for sym in symbols if sym.strip())
            self._ensure_hub_running()

    async def remove_tick_listener(
        self,
        listener: Callable[[LiveTick], Awaitable[None]],
    ) -> None:
        async with self._lock:
            if listener in self._tick_listeners:
                self._tick_listeners.remove(listener)
            if not self._clients and not self._tick_listeners:
                await self._stop_hub_locked()

    async def ensure_symbol_tracked(self, symbol: str) -> None:
        clean = symbol.strip().upper()
        if not clean:
            return
        async with self._lock:
            self._listener_symbols.add(clean)
            if self._tick_listeners or self._clients:
                self._ensure_hub_running()

    def get_latest_price(self, symbol: str) -> float | None:
        clean = symbol.strip().upper()
        tick = self._last_ticks.get(clean)
        if tick is not None:
            return tick.price
        return self._last_prices.get(clean)

    def get_latest_tick(self, symbol: str) -> LiveTick | None:
        return self._last_ticks.get(symbol.strip().upper())

    def mark_tick_received(
        self,
        symbol: str,
        *,
        mono_ts: float | None = None,
        recovery_streak_required: int = 3,
    ) -> None:
        clean = symbol.strip().upper()
        now = time.monotonic() if mono_ts is None else mono_ts
        prev_mono = self._last_tick_mono.get(clean)
        self._last_tick_mono[clean] = now
        threshold = self.stale_threshold_seconds(clean)
        if prev_mono is not None and (now - prev_mono) <= threshold:
            streak = self._fresh_tick_streak.get(clean, 0) + 1
        else:
            streak = 1
        self._fresh_tick_streak[clean] = streak
        if self._feed_stale_state.get(clean) and streak >= recovery_streak_required:
            self._feed_stale_state[clean] = False

    def stale_threshold_seconds(self, symbol: str) -> float:
        provider_name = resolve_provider_name(symbol, "auto")
        if provider_name == "kotak_neo":
            return 10.0
        return 5.0

    def is_feed_stale(
        self,
        symbol: str,
        *,
        now_mono: float | None = None,
        now_ist: datetime | None = None,
        require_seen: bool = False,
    ) -> tuple[bool, float, float]:
        clean = symbol.strip().upper()
        provider_name = resolve_provider_name(clean, "auto")
        threshold = self.stale_threshold_seconds(clean)
        if provider_name == "kotak_neo":
            from ..execution.reconciler import is_ist_market_hours

            if not is_ist_market_hours(now_ist):
                return False, 0.0, threshold

        last_mono = self._last_tick_mono.get(clean)
        if last_mono is None:
            return (True, threshold + 1.0, threshold) if require_seen else (False, 0.0, threshold)

        now = time.monotonic() if now_mono is None else now_mono
        age = max(0.0, now - last_mono)
        if age > threshold:
            self._feed_stale_state[clean] = True
            self._fresh_tick_streak[clean] = 0
            return True, age, threshold
        if self._feed_stale_state.get(clean):
            return True, age, threshold
        return False, age, threshold

    def _ensure_hub_running(self) -> None:
        if self._hub_task is None or self._hub_task.done():
            self._stop_event = asyncio.Event()
            self._hub_task = asyncio.create_task(self._multiplex_loop())
        if self._binance_task is None or self._binance_task.done():
            binance = self.providers["binance"]
            if isinstance(binance, BinanceProvider):
                self._binance_task = asyncio.create_task(
                    binance.stream_quotes(
                        ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
                        self._broadcast_tick,
                        self._stop_event,
                    )
                )
        if self._finnhub_task is None or self._finnhub_task.done():
            finnhub = self.providers["finnhub"]
            if isinstance(finnhub, FinnhubProvider) and finnhub.is_configured():
                self._finnhub_task = asyncio.create_task(
                    finnhub.stream_quotes(
                        ["EUR/USD", "GBP/USD", "USD/JPY", "NVDA", "AAPL"],
                        self._broadcast_tick,
                        self._stop_event,
                    )
                )

    async def _stop_hub_locked(self) -> None:
        self._stop_event.set()
        for task in (self._hub_task, self._binance_task, self._finnhub_task):
            if task is not None and not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        self._hub_task = None
        self._binance_task = None
        self._finnhub_task = None

    async def _broadcast_tick(self, tick: LiveTick) -> None:
        self._last_prices[tick.symbol] = tick.price
        self._last_changes[tick.symbol] = tick.change_pct
        self._last_ticks[tick.symbol] = tick
        self.mark_tick_received(tick.symbol)

        async with self._lock:
            targets = [
                ws
                for ws, subs in self._clients.items()
                if not subs or tick.symbol in subs
            ]
            listeners = list(self._tick_listeners)

        for listener in listeners:
            with contextlib.suppress(Exception):
                await listener(tick)

        if not targets:
            return

        payload = tick.model_dump()
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            await self.unregister_client(ws)

    async def _poll_or_simulate_symbol(self, symbol: str) -> LiveTick:
        provider_name = resolve_provider_name(symbol, "auto")
        provider = self.providers[provider_name]
        if provider.is_configured():
            try:
                tick = await provider.get_quote(symbol)
                self.mark_tick_received(symbol)
                return tick
            except Exception as exc:
                logger.debug("Provider quote fallback for %s: %s", symbol, exc)

        # Rate-limit-safe shared fallback tick
        prev = self._last_prices.get(symbol, 150.0)
        decimals = 4 if prev < 10 else 2
        step = prev * random.uniform(-0.0014, 0.0015)
        next_px = round(max(0.01, prev + step), decimals)
        spread = round(max(0.0001 if prev < 10 else 0.01, next_px * 0.0003), decimals)
        base_chg = self._last_changes.get(symbol, 0.0)
        next_chg = round(base_chg + ((next_px - prev) / prev) * 100.0, 4)

        return LiveTick(
            symbol=symbol,
            price=next_px,
            bid=round(next_px - spread, decimals),
            ask=round(next_px + spread, decimals),
            change_pct=next_chg,
            timestamp=int(time.time()),
            source="quantloom-sim",
        )

    async def _multiplex_loop(self) -> None:
        while not self._stop_event.is_set():
            async with self._lock:
                symbols: set[str] = set(self._listener_symbols)
                for subs in self._clients.values():
                    symbols.update(subs)
                if not symbols:
                    symbols = {"BTCUSDT", "ETHUSDT", "NVDA", "AAPL", "^NSEI", "EUR/USD"}

            ticks = await asyncio.gather(
                *(self._poll_or_simulate_symbol(sym) for sym in sorted(symbols)),
                return_exceptions=True,
            )
            for item in ticks:
                if self._stop_event.is_set():
                    break
                if isinstance(item, LiveTick):
                    await self._broadcast_tick(item)
            await asyncio.sleep(2.0)

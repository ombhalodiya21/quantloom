"""Yahoo Finance delayed feed provider backed by ``yfinance`` 1.8+.

Rules enforced here:
- Never pass a custom ``requests.Session`` / ``requests_cache`` session; let
  yfinance manage its own ``curl_cffi`` client.
- Run blocking ``yfinance`` calls inside ``asyncio.to_thread``.
- Reject empty DataFrames so rate-limited responses never write empty rows.
- Translate HTTP 429 / ``YFRateLimitError`` into ``ProviderRateLimitError``.
"""

from __future__ import annotations

import asyncio
import math
from datetime import UTC, datetime
from typing import Any

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from core.contracts import Instrument, OHLCVBar
from core.providers.base import (
    BaseFeedProvider,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from core.registry import get_default_registry

# Canonical QuantLoom timeframe -> safe (period, interval) pair for Yahoo.
TIMEFRAME_MAP: dict[str, tuple[str, str]] = {
    "1m": ("5d", "1m"),
    "5m": ("1mo", "5m"),
    "15m": ("1mo", "15m"),
    "1h": ("3mo", "60m"),
    "1d": ("2y", "1d"),
}

_COMMODITY_FALLBACK = {
    "GC": "GC=F",
    "GOLD": "GC=F",
    "SI": "SI=F",
    "SILVER": "SI=F",
    "CL": "CL=F",
    "BZ": "BZ=F",
    "NG": "NG=F",
}
_INDEX_FALLBACK = {
    "NIFTY": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "SENSEX": "^BSESN",
    "SPX": "^GSPC",
    "NDX": "^NDX",
    "DJI": "^DJI",
    "DAX": "^GDAXI",
    "N225": "^N225",
    "HSI": "^HSI",
    "VIX": "^VIX",
    "INDIAVIX": "^INDIAVIX",
    "DXY": "DX-Y.NYB",
}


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
    if isinstance(exc, YFRateLimitError):
        return True
    for attr in ("status_code", "status", "code"):
        if getattr(exc, attr, None) == 429:
            return True
    response = getattr(exc, "response", None)
    if response is not None and getattr(response, "status_code", None) == 429:
        return True
    message = str(exc).lower()
    return (
        "429" in message
        or "too many requests" in message
        or "rate limit" in message
        or "rate limited" in message
    )


def _timestamp_to_utc(value: Any) -> datetime | None:
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError):
        return None
    if timestamp is pd.NaT or pd.isna(timestamp):
        return None
    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize("UTC")
    else:
        timestamp = timestamp.tz_convert("UTC")
    return timestamp.to_pydatetime()


def _cell(row: Any, *names: str) -> Any:
    for name in names:
        try:
            value = row.get(name)
        except AttributeError:
            return None
        if value is not None:
            return value
    return None


class YFinanceProvider(BaseFeedProvider):
    """Delayed Yahoo Finance OHLCV/quote provider using ``yfinance`` 1.8+."""

    name = "yfinance"
    tier = "free"
    freshness = "delayed"
    timeframe_map = TIMEFRAME_MAP

    def __init__(
        self,
        *,
        max_retries: int = 2,
        backoff_base_sec: float = 0.25,
    ) -> None:
        self.max_retries = max(0, int(max_retries))
        self.backoff_base_sec = max(0.0, float(backoff_base_sec))

    # ------------------------------------------------------------------
    # Symbol resolution
    # ------------------------------------------------------------------

    def _resolve_symbol(self, instrument: Instrument) -> str:
        mapped = get_default_registry().provider_symbol(instrument.canonical_id, self.name)
        if mapped:
            return mapped

        raw = instrument.symbol.strip().upper()
        if not raw:
            return instrument.canonical_id
        if raw.startswith("^") or "." in raw or "=" in raw:
            return raw

        venue = instrument.venue.upper()
        if venue == "NSE":
            return f"{raw}.NS"
        if venue == "NFO":
            return _INDEX_FALLBACK.get(raw, f"{raw}.NS")
        if venue == "IDX":
            return _INDEX_FALLBACK.get(raw, raw)
        if venue in {"COMEX", "MCX"}:
            return _COMMODITY_FALLBACK.get(raw, raw)
        if venue == "FX":
            return f"{raw}=X"
        if venue == "CRYPTO":
            if raw.endswith("USDT") and len(raw) > 4:
                return f"{raw[:-4]}-USD"
            return raw
        return raw

    # ------------------------------------------------------------------
    # Blocking yfinance operations (executed via asyncio.to_thread)
    # ------------------------------------------------------------------

    def _history_sync(
        self,
        symbol: str,
        period: str,
        interval: str,
    ) -> pd.DataFrame:
        # Never pass a custom session; yfinance manages its own curl_cffi session.
        ticker = yf.Ticker(symbol)
        return ticker.history(
            period=period,
            interval=interval,
            auto_adjust=False,
            actions=False,
            prepost=False,
            timeout=10,
        )

    async def _history_with_retries(
        self,
        symbol: str,
        period: str,
        interval: str,
    ) -> pd.DataFrame:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return await asyncio.to_thread(
                    self._history_sync, symbol, period, interval
                )
            except Exception as exc:
                if _is_rate_limit_error(exc):
                    raise ProviderRateLimitError(
                        f"Yahoo Finance rate limit exceeded for {symbol}."
                    ) from exc
                last_error = exc
                if attempt >= self.max_retries:
                    break
                if self.backoff_base_sec:
                    await asyncio.sleep(self.backoff_base_sec * (2**attempt))
        raise ProviderUnavailableError(
            f"Unable to fetch data from Yahoo Finance for {symbol}."
        ) from last_error

    # ------------------------------------------------------------------
    # Normalization
    # ------------------------------------------------------------------

    def _normalize_frame(
        self,
        frame: Any,
        instrument: Instrument,
        timeframe: str,
        limit: int,
    ) -> list[OHLCVBar]:
        if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
            return []
        if limit <= 0:
            return []

        bars: list[OHLCVBar] = []
        for index, row in frame.iterrows():
            open_price = _to_float(_cell(row, "Open", "open"))
            high_price = _to_float(_cell(row, "High", "high"))
            low_price = _to_float(_cell(row, "Low", "low"))
            close_price = _to_float(_cell(row, "Close", "close"))
            if None in (open_price, high_price, low_price, close_price):
                continue
            assert open_price is not None
            assert high_price is not None
            assert low_price is not None
            assert close_price is not None

            # Keep OHLC bounds internally consistent even if a feed glitches.
            high = max(high_price, open_price, close_price, low_price)
            low = min(low_price, open_price, close_price, high_price)
            volume = _to_float(_cell(row, "Volume", "volume")) or 0.0
            timestamp = _timestamp_to_utc(index)
            if timestamp is None:
                continue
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

    # ------------------------------------------------------------------
    # BaseFeedProvider API
    # ------------------------------------------------------------------

    async def fetch_ohlcv(
        self, instrument: Instrument, timeframe: str, limit: int = 300
    ) -> list[OHLCVBar]:
        if timeframe not in TIMEFRAME_MAP:
            raise ValueError(f"Unsupported timeframe for yfinance: {timeframe}")
        if limit <= 0:
            return []

        period, interval = TIMEFRAME_MAP[timeframe]
        symbol = self._resolve_symbol(instrument)
        frame = await self._history_with_retries(symbol, period, interval)
        return self._normalize_frame(frame, instrument, timeframe, limit)

    async def fetch_quote(self, instrument: Instrument) -> dict[str, Any]:
        symbol = self._resolve_symbol(instrument)
        frame = await self._history_with_retries(symbol, "5d", "1d")
        bars = self._normalize_frame(frame, instrument, "1d", limit=2)
        if not bars:
            raise ProviderUnavailableError(
                f"No quote data returned by Yahoo Finance for {symbol}."
            )

        latest = bars[-1]
        previous_close = bars[-2].close if len(bars) >= 2 else latest.open
        change = latest.close - previous_close
        change_pct = (change / previous_close * 100.0) if previous_close else 0.0
        return {
            "canonical_id": instrument.canonical_id,
            "symbol": symbol,
            "price": latest.close,
            "previous_close": previous_close,
            "change_pct": round(change_pct, 4),
            "volume": latest.volume,
            "timestamp": latest.timestamp.astimezone(UTC)
            .isoformat()
            .replace("+00:00", "Z"),
            "source": self.name,
        }


__all__ = ["TIMEFRAME_MAP", "YFinanceProvider"]

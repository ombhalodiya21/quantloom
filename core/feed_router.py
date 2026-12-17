"""Dual-mode feed router with DuckDB cache-first reads and stale fallback."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict

from core.calendar import MarketCalendar
from core.contracts import AssetClass, Instrument, OHLCVBar, Provenance, utc_now
from core.providers.base import (
    BaseFeedProvider,
    ProviderError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from core.providers.binance_provider import BinancePublicProvider
from core.providers.yfinance_provider import YFinanceProvider
from core.registry import InstrumentRegistry
from core.storage import MarketStore

FeedMode = Literal["free", "byo_api"]
SUPPORTED_TIMEFRAMES = frozenset({"1m", "5m", "15m", "1h", "1d"})


class FeedModeRequest(BaseModel):
    """Request body for switching the active feed router mode."""

    model_config = ConfigDict(extra="forbid")

    mode: FeedMode


def _default_free_providers() -> dict[AssetClass, BaseFeedProvider]:
    yfinance = YFinanceProvider()
    binance = BinancePublicProvider()
    return {
        AssetClass.INDIA_EQUITY: yfinance,
        AssetClass.INDIA_FNO: yfinance,
        AssetClass.GLOBAL_INDEX: yfinance,
        AssetClass.COMMODITY: yfinance,
        AssetClass.FOREX: yfinance,
        AssetClass.US_EQUITY: yfinance,
        AssetClass.CRYPTO: binance,
    }


def _bar_to_dict(bar: OHLCVBar) -> dict[str, Any]:
    return bar.model_dump(mode="json")


def _normalize_now(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _cache_age_seconds(
    store: MarketStore,
    canonical_id: str,
    timeframe: str,
    bars: list[OHLCVBar],
    now: datetime,
) -> float:
    """Age in seconds since the bars were ingested (or newest bar timestamp fallback)."""
    getter = getattr(store, "get_bars_cache_timestamp", None)
    ingested_at = getter(canonical_id, timeframe) if callable(getter) else None
    reference = ingested_at if ingested_at is not None else bars[-1].timestamp
    age = (now - _normalize_now(reference)).total_seconds()
    return max(0.0, age)


class FeedRouter:
    """Route market-data reads through DuckDB cache and free/BYO providers."""

    def __init__(
        self,
        store: MarketStore,
        registry: InstrumentRegistry | None = None,
        mode: FeedMode = "free",
        free_providers: Mapping[AssetClass, BaseFeedProvider] | None = None,
        live_providers: Mapping[AssetClass, BaseFeedProvider] | None = None,
        calendar: MarketCalendar | None = None,
        clock: Callable[[], datetime] | None = None,
        respect_market_hours: bool = True,
    ) -> None:
        if mode not in ("free", "byo_api"):
            raise ValueError(f"Unsupported feed mode: {mode}")
        self.store = store
        self.registry = registry or InstrumentRegistry()
        self.calendar = calendar or MarketCalendar()
        self._clock = clock or utc_now
        self.respect_market_hours = respect_market_hours
        self.mode: FeedMode = mode
        self.free_providers: dict[AssetClass, BaseFeedProvider] = (
            _default_free_providers()
        )
        if free_providers:
            self.free_providers.update(free_providers)
        self.live_providers: dict[AssetClass, BaseFeedProvider] = dict(
            live_providers or {}
        )

    def set_mode(self, mode: str) -> None:
        """Switch between free and BYO API provider selection."""
        if mode not in ("free", "byo_api"):
            raise ValueError(f"Unsupported feed mode: {mode}")
        self.mode = cast(FeedMode, mode)

    def _select_provider(
        self, asset_class: AssetClass
    ) -> tuple[BaseFeedProvider | None, list[str]]:
        warnings: list[str] = []
        provider: BaseFeedProvider | None = None
        if self.mode == "byo_api":
            provider = self.live_providers.get(asset_class)
            if provider is None:
                warnings.append(
                    f"No BYO API provider registered for {asset_class.value}; "
                    "falling back to the free provider."
                )
        if provider is None:
            provider = self.free_providers.get(asset_class)
        return provider, warnings

    async def get_bars(
        self,
        canonical_id: str,
        timeframe: str = "1d",
        limit: int = 300,
        max_cache_age_sec: int = 300,
        now: datetime | None = None,
    ) -> tuple[list[dict[str, Any]], Provenance, list[str]]:
        """Return normalized bars, provenance, and warnings for ``canonical_id``.

        Cache-first: fresh DuckDB rows are served without touching a provider.
        While the instrument's market is closed, DuckDB cache is served without
        polling upstream providers (stale rows carry an explanatory warning).
        If the upstream fails or rate-limits while open and stale rows exist,
        stale rows are returned with ``freshness="stale"``.
        """
        started_at = time.perf_counter()
        instrument: Instrument | None = self.registry.get(canonical_id)
        if instrument is None:
            raise KeyError(canonical_id)
        if timeframe not in SUPPORTED_TIMEFRAMES:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        if limit <= 0:
            return (
                [],
                Provenance(
                    source="duckdb-cache",
                    tier="cache",
                    freshness="cached",
                    fetched_at=utc_now(),
                    latency_ms=max(
                        0.0,
                        round((time.perf_counter() - started_at) * 1000.0, 3),
                    ),
                ),
                [],
            )

        current = _normalize_now(now if now is not None else self._clock())
        market = self.calendar.market_for_instrument(instrument)
        market_open = (not self.respect_market_hours) or self.calendar.is_market_open(
            market, current
        )

        cached_all = self.store.get_bars(canonical_id, timeframe)
        cached_bars = cached_all[-limit:] if cached_all else []
        age_sec: float | None = None
        if cached_bars:
            age_sec = _cache_age_seconds(
                self.store, canonical_id, timeframe, cached_bars, current
            )
            if age_sec <= max_cache_age_sec:
                latency_ms = max(
                    0.0,
                    round((time.perf_counter() - started_at) * 1000.0, 3),
                )
                provenance = Provenance(
                    source="duckdb-cache",
                    tier="cache",
                    freshness="cached",
                    fetched_at=utc_now(),
                    latency_ms=latency_ms,
                )
                return [_bar_to_dict(bar) for bar in cached_bars], provenance, []

        if not market_open:
            latency_ms = max(
                0.0,
                round((time.perf_counter() - started_at) * 1000.0, 3),
            )
            provenance = Provenance(
                source="duckdb-cache",
                tier="cache",
                freshness="stale",
                fetched_at=utc_now(),
                latency_ms=latency_ms,
            )
            if cached_bars:
                warnings = [
                    f"Market '{market.value}' is closed; serving cached bars "
                    "without polling upstream."
                ]
                return [_bar_to_dict(bar) for bar in cached_bars], provenance, warnings
            warnings = [
                f"Market '{market.value}' is closed and no cached bars are "
                "available; upstream polling was skipped."
            ]
            return [], provenance, warnings

        provider, warnings = self._select_provider(instrument.asset_class)
        if provider is None:
            if cached_bars:
                warnings.append(
                    f"No feed provider available for {instrument.asset_class.value}; "
                    "serving stale cached bars."
                )
                latency_ms = max(
                    0.0,
                    round((time.perf_counter() - started_at) * 1000.0, 3),
                )
                provenance = Provenance(
                    source="duckdb-cache",
                    tier="cache",
                    freshness="stale",
                    fetched_at=utc_now(),
                    latency_ms=latency_ms,
                )
                return (
                    [_bar_to_dict(bar) for bar in cached_bars],
                    provenance,
                    warnings,
                )
            raise ProviderUnavailableError(
                f"No feed provider available for {instrument.asset_class.value}."
            )

        try:
            fetched = await provider.fetch_ohlcv(instrument, timeframe, limit=limit)
            if not fetched:
                raise ProviderUnavailableError(
                    f"Provider '{provider.name}' returned no bars for {canonical_id}."
                )
            ordered = sorted(fetched, key=lambda bar: bar.timestamp)[-limit:]
            self.store.upsert_bars(ordered)
        except Exception as exc:
            if cached_bars:
                reason = (
                    "rate-limited"
                    if isinstance(exc, ProviderRateLimitError)
                    else "unavailable"
                )
                warnings.append(
                    f"Upstream provider '{provider.name}' is {reason}; "
                    "serving stale cached bars from DuckDB."
                )
                latency_ms = max(
                    0.0,
                    round((time.perf_counter() - started_at) * 1000.0, 3),
                )
                provenance = Provenance(
                    source="duckdb-cache",
                    tier="cache",
                    freshness="stale",
                    fetched_at=utc_now(),
                    latency_ms=latency_ms,
                )
                return (
                    [_bar_to_dict(bar) for bar in cached_bars],
                    provenance,
                    warnings,
                )
            if isinstance(exc, ProviderError):
                raise
            raise ProviderUnavailableError(
                f"Failed to fetch market data from provider '{provider.name}'."
            ) from exc

        latency_ms = max(
            0.0, round((time.perf_counter() - started_at) * 1000.0, 3)
        )
        freshness: Literal["live", "delayed"] = (
            "live"
            if provider.name == "binance"
            else getattr(provider, "freshness", "delayed")
        )
        provenance = Provenance(
            source=provider.name,
            tier=provider.tier,
            freshness=freshness,
            fetched_at=utc_now(),
            latency_ms=latency_ms,
        )
        return [_bar_to_dict(bar) for bar in ordered], provenance, warnings


__all__ = [
    "FeedMode",
    "FeedModeRequest",
    "FeedRouter",
    "SUPPORTED_TIMEFRAMES",
]

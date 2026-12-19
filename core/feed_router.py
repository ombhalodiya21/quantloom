"""Dual-mode feed router with DuckDB cache-first reads and stale fallback."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict

from core.calendar import MarketCalendar as CoreMarketCalendar
from core.calendar_master import MarketCalendar as MasterCalendar
from core.contracts import AssetClass, Instrument, OHLCVBar, Provenance, utc_now
from core.corp_actions import CorporateActionEngine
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
# While an exchange is closed, extend cache TTL so weekend/overnight reads do
# not trigger unnecessary upstream polling.
CLOSED_MARKET_TTL_MULTIPLIER = 12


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
        calendar: CoreMarketCalendar | MasterCalendar | None = None,
        clock: Callable[[], datetime] | None = None,
        respect_market_hours: bool = True,
        master_calendar: MasterCalendar | None = None,
        corp_actions: CorporateActionEngine | None = None,
    ) -> None:
        if mode not in ("free", "byo_api"):
            raise ValueError(f"Unsupported feed mode: {mode}")
        self.store = store
        self.registry = registry or InstrumentRegistry()
        resolved_calendar = calendar
        if resolved_calendar is not None and not hasattr(
            resolved_calendar, "market_for_instrument"
        ):
            # Master calendar injected through the legacy ``calendar`` arg.
            if master_calendar is None:
                master_calendar = cast(MasterCalendar, resolved_calendar)
            resolved_calendar = CoreMarketCalendar()
        self.calendar = resolved_calendar or CoreMarketCalendar()
        self.master_calendar: MasterCalendar = master_calendar or MasterCalendar()
        if corp_actions is not None:
            self.corp_actions: CorporateActionEngine | None = corp_actions
        else:
            try:
                self.corp_actions = CorporateActionEngine(store)
            except Exception:
                self.corp_actions = None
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

    @property
    def calendar(self) -> CoreMarketCalendar:
        return self._calendar

    @calendar.setter
    def calendar(self, value: CoreMarketCalendar) -> None:
        self._calendar = value
        self._legacy_is_custom = type(value) is not CoreMarketCalendar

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

    def _is_market_open(
        self, instrument: Instrument, current: datetime
    ) -> bool:
        """Combine master session status with the market calendar."""
        master_open = True
        try:
            raw = self.master_calendar.is_market_open(
                instrument.asset_class, current
            )
            if isinstance(raw, dict):
                master_open = bool(raw.get("is_open", False))
            else:
                master_open = bool(raw)
        except Exception:
            master_open = True
        try:
            legacy_market = self.calendar.market_for_instrument(instrument)
            legacy_open = bool(self.calendar.is_market_open(legacy_market, current))
        except Exception:
            legacy_open = True
        if self._legacy_is_custom:
            # Preserve explicit test/application overrides of the legacy calendar.
            return legacy_open
        return legacy_open and master_open

    def _serialize_bars(
        self,
        canonical_id: str,
        bars: list[OHLCVBar],
        adjusted: bool,
    ) -> list[dict[str, Any]]:
        payload = [_bar_to_dict(bar) for bar in bars]
        if not adjusted or not payload or self.corp_actions is None:
            return payload
        actions = self.corp_actions.get_actions(canonical_id)
        if not actions:
            return payload
        return CorporateActionEngine.adjust_bars(payload, actions)

    async def get_bars(
        self,
        canonical_id: str,
        timeframe: str = "1d",
        limit: int = 300,
        max_cache_age_sec: int = 300,
        now: datetime | None = None,
        adjusted: bool = False,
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
        market_open = (not self.respect_market_hours) or self._is_market_open(
            instrument, current
        )
        effective_max_age = max_cache_age_sec
        if not market_open:
            effective_max_age = max(
                max_cache_age_sec,
                max_cache_age_sec * CLOSED_MARKET_TTL_MULTIPLIER,
            )

        cached_all = self.store.get_bars(canonical_id, timeframe)
        cached_bars = cached_all[-limit:] if cached_all else []
        age_sec: float | None = None
        if cached_bars:
            age_sec = _cache_age_seconds(
                self.store, canonical_id, timeframe, cached_bars, current
            )
            if age_sec <= effective_max_age:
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
                return (
                    self._serialize_bars(canonical_id, cached_bars, adjusted),
                    provenance,
                    [],
                )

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
                return (
                    self._serialize_bars(canonical_id, cached_bars, adjusted),
                    provenance,
                    warnings,
                )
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
                    self._serialize_bars(canonical_id, cached_bars, adjusted),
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
                    self._serialize_bars(canonical_id, cached_bars, adjusted),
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
        return (
            self._serialize_bars(canonical_id, ordered, adjusted),
            provenance,
            warnings,
        )


__all__ = [
    "FeedMode",
    "FeedModeRequest",
    "FeedRouter",
    "SUPPORTED_TIMEFRAMES",
]

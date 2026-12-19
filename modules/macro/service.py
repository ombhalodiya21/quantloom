"""MacroIntelligenceService: macro pulse, deduplicated news wire, and calendar."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from core.config import Settings, get_settings
from core.contracts import CatalystEvent, Provenance, utc_now
from core.feed_router import FeedRouter
from core.registry import InstrumentRegistry, get_default_registry
from core.storage import MarketStore
from modules.macro.calendar_events import MacroCalendar
from modules.macro.deduplicator import classify_impact
from modules.macro.fred_macro import (
    FRED_SERIES,
    FredClient,
    FredSeriesSnapshot,
    default_tier,
    snapshot_to_catalyst_event,
)
from modules.macro.rss_ingestor import RssIngestor
from modules.macro.sec_edgar import SecEdgarFetcher


@dataclass(frozen=True)
class MarketDriverSpec:
    canonical_id: str
    label: str
    unit: str


PULSE_MARKET_DRIVERS: tuple[MarketDriverSpec, ...] = (
    MarketDriverSpec("IDX:DXY", "DXY", "index"),
    MarketDriverSpec("COMEX:BZ", "BRENT", "USD/bbl"),
    MarketDriverSpec("FX:USDINR", "USD/INR", "INR"),
    MarketDriverSpec("IDX:INDIAVIX", "INDIAVIX", "index"),
    MarketDriverSpec("NFO:NIFTY", "NIFTY", "index"),
    MarketDriverSpec("IDX:SPX", "SPX", "index"),
    MarketDriverSpec("CRYPTO:BTCUSDT", "BTC", "USD"),
)

PULSE_DRIVER_IDS: tuple[str, ...] = (
    "IDX:DXY",
    "FRED:DGS10",
    "COMEX:BZ",
    "FX:USDINR",
    "IDX:INDIAVIX",
    "NFO:NIFTY",
    "IDX:SPX",
    "CRYPTO:BTCUSDT",
)

EXTENDED_FRED_IDS: tuple[str, ...] = ("DGS2", "T10Y2Y", "FEDFUNDS")


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


class MacroIntelligenceService:
    """Orchestrate macro/RSS/SEC/FRED ingestion and DuckDB-backed queries."""

    def __init__(
        self,
        store: MarketStore,
        registry: InstrumentRegistry | None = None,
        feed_router: FeedRouter | None = None,
        settings: Settings | None = None,
        *,
        rss_ingestor: RssIngestor | None = None,
        sec_fetcher: SecEdgarFetcher | None = None,
        fred_client: FredClient | None = None,
        calendar: MacroCalendar | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.registry = registry or get_default_registry()
        self.feed_router = feed_router
        self.settings = settings or get_settings()
        self.clock = clock or utc_now
        self.rss_ingestor = rss_ingestor or RssIngestor(
            registry=self.registry, settings=self.settings
        )
        self.sec_fetcher = sec_fetcher or SecEdgarFetcher(
            settings=self.settings, registry=self.registry
        )
        self.fred_client = fred_client or FredClient(settings=self.settings)
        self.calendar = calendar or MacroCalendar(settings=self.settings)

    # ------------------------------------------------------------------
    # FRED cache helpers (stored in DuckDB catalysts as category macro_series)
    # ------------------------------------------------------------------

    def _fred_cache(self) -> dict[str, dict[str, Any]]:
        cached: dict[str, dict[str, Any]] = {}
        rows = self.store.query_catalysts(category="macro_series", limit=100)
        for row in rows:
            payload = row.get("payload")
            if not isinstance(payload, dict):
                continue
            series_id = payload.get("series_id")
            if not series_id:
                raw_id = str(row.get("id") or "")
                series_id = raw_id.split(":", 1)[-1] if ":" in raw_id else raw_id
            cached[str(series_id)] = payload
        return cached

    def _fred_item(
        self,
        series_id: str,
        cached: dict[str, dict[str, Any]],
        started_at: float,
    ) -> dict[str, Any]:
        spec = FRED_SERIES[series_id]
        payload = cached.get(series_id)
        tier = default_tier(self.settings)
        latency = max(0.0, round((time.perf_counter() - started_at) * 1000.0, 3))
        if payload is None:
            provenance = Provenance(
                source="FRED",
                tier="byo_api" if tier == "byo_api" else "free",
                freshness="stale",
                fetched_at=utc_now(),
                latency_ms=latency,
            )
            return {
                "canonical_id": spec.canonical_id,
                "symbol": spec.label,
                "label": spec.label,
                "name": spec.name,
                "value": None,
                "change_pct": None,
                "delta": None,
                "unit": spec.unit,
                "asset_class": None,
                "tradable": False,
                "freshness": "stale",
                "source": "FRED",
                "as_of": None,
                "provenance": provenance.model_dump(mode="json"),
            }

        latest = payload.get("latest")
        previous = payload.get("previous")
        delta = payload.get("delta")
        change_pct = payload.get("change_pct")
        if delta is None and latest is not None and previous is not None:
            delta = round(float(latest) - float(previous), 4)
            if previous != 0:
                change_pct = round((float(delta) / float(previous)) * 100.0, 4)
        provenance = Provenance(
            source="FRED",
            tier="byo_api" if tier == "byo_api" else "free",
            freshness="cached",
            fetched_at=utc_now(),
            latency_ms=latency,
        )
        return {
            "canonical_id": spec.canonical_id,
            "symbol": spec.label,
            "label": spec.label,
            "name": spec.name,
            "value": latest,
            "change_pct": change_pct,
            "delta": delta,
            "unit": spec.unit,
            "asset_class": None,
            "tradable": False,
            "freshness": "cached",
            "source": "FRED",
            "as_of": payload.get("observed_at"),
            "provenance": provenance.model_dump(mode="json"),
        }

    def _market_item(self, spec: MarketDriverSpec, started_at: float) -> dict[str, Any]:
        instrument = self.registry.get(spec.canonical_id)
        symbol = instrument.symbol if instrument is not None else spec.label
        name = instrument.name if instrument is not None else spec.canonical_id
        asset_class = instrument.asset_class.value if instrument is not None else None
        bars = self.store.get_bars(spec.canonical_id, "1d")
        latency = max(0.0, round((time.perf_counter() - started_at) * 1000.0, 3))
        if not bars:
            provenance = Provenance(
                source="duckdb-cache",
                tier="cache",
                freshness="stale",
                fetched_at=utc_now(),
                latency_ms=latency,
            )
            return {
                "canonical_id": spec.canonical_id,
                "symbol": symbol,
                "label": spec.label,
                "name": name,
                "value": None,
                "change_pct": None,
                "delta": None,
                "unit": spec.unit,
                "asset_class": asset_class,
                "tradable": instrument is not None,
                "freshness": "stale",
                "source": "duckdb-cache",
                "as_of": None,
                "provenance": provenance.model_dump(mode="json"),
            }

        latest_bar = bars[-1]
        previous_bar = bars[-2] if len(bars) >= 2 else None
        value = latest_bar.close
        delta: float | None = None
        change_pct: float | None = None
        if previous_bar is not None and previous_bar.close != 0:
            delta = round(value - previous_bar.close, 6)
            change_pct = round((delta / previous_bar.close) * 100.0, 4)
        provenance = Provenance(
            source="duckdb-cache",
            tier="cache",
            freshness="cached",
            fetched_at=utc_now(),
            latency_ms=latency,
        )
        return {
            "canonical_id": spec.canonical_id,
            "symbol": symbol,
            "label": spec.label,
            "name": name,
            "value": value,
            "change_pct": change_pct,
            "delta": delta,
            "unit": spec.unit,
            "asset_class": asset_class,
            "tradable": instrument is not None,
            "freshness": "cached",
            "source": "duckdb-cache",
            "as_of": _iso(latest_bar.timestamp),
            "provenance": provenance.model_dump(mode="json"),
        }

    # ------------------------------------------------------------------
    # Macro pulse (8-driver strip + optional FRED rates extension)
    # ------------------------------------------------------------------

    def get_macro_pulse(self, *, extended: bool = False) -> list[dict[str, Any]]:
        """Return the cross-asset macro driver strip with per-item provenance."""
        started_at = time.perf_counter()
        fred_cached = self._fred_cache()
        by_id: dict[str, dict[str, Any]] = {}

        for spec in PULSE_MARKET_DRIVERS:
            by_id[spec.canonical_id] = self._market_item(spec, started_at)

        ordered_ids: list[str] = list(PULSE_DRIVER_IDS)
        if extended:
            ordered_ids.extend(f"FRED:{series_id}" for series_id in EXTENDED_FRED_IDS)

        items: list[dict[str, Any]] = []
        for canonical_id in ordered_ids:
            if canonical_id in by_id:
                items.append(by_id[canonical_id])
                continue
            if canonical_id.startswith("FRED:"):
                series_id = canonical_id.split(":", 1)[1]
                if series_id in FRED_SERIES:
                    items.append(self._fred_item(series_id, fred_cached, started_at))
        return items

    # ------------------------------------------------------------------
    # Deduplicated news wire
    # ------------------------------------------------------------------

    def get_news(
        self,
        canonical_id: str | None = None,
        category: str | None = None,
        impact: str | None = None,
        q: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Query DuckDB ``catalysts`` table with safe VARIANT payload extraction."""
        if limit <= 0:
            return []
        normalized_canonical = (
            canonical_id.strip() if canonical_id and canonical_id.strip() else None
        )
        normalized_category = category.strip().lower() if category and category.strip() else None
        if normalized_category == "all":
            normalized_category = None
        normalized_impact = impact.strip().lower() if impact and impact.strip() else None
        if normalized_impact == "all":
            normalized_impact = None
        needle = q.strip().lower() if q and q.strip() else None

        fetch_limit = max(limit * 5, 200)
        rows = self.store.query_catalysts(
            canonical_id=normalized_canonical,
            category=normalized_category,
            limit=fetch_limit,
            q=needle,
        )

        results: list[dict[str, Any]] = []
        for row in rows:
            row_category = str(row.get("category") or "").lower()
            if row_category == "macro_series" and normalized_category != "macro_series":
                continue
            payload = row.get("payload")
            if not isinstance(payload, dict):
                payload = {}
            title = str(row.get("title") or "")
            summary = row.get("summary") or payload.get("summary") or ""
            item_impact = str(
                payload.get("impact") or classify_impact(title, row_category)
            ).lower()
            if normalized_impact is not None and item_impact != normalized_impact:
                continue
            if needle is not None:
                haystack = " ".join(
                    [
                        title,
                        str(summary or ""),
                        " ".join(str(cid) for cid in row.get("canonical_ids") or []),
                    ]
                ).lower()
                if needle not in haystack:
                    continue
            item = {
                "id": row.get("id"),
                "canonical_ids": list(row.get("canonical_ids") or []),
                "category": row_category,
                "title": title,
                "summary": summary,
                "occurred_at": row.get("occurred_at"),
                "source": row.get("source"),
                "source_url": row.get("source_url"),
                "impact": item_impact,
                "region": payload.get("region"),
                "feed_id": payload.get("feed_id"),
                "attachment_url": payload.get("attachment_url"),
                "payload": payload,
            }
            results.append(item)
            if len(results) >= limit:
                break
        return results

    # ------------------------------------------------------------------
    # Upcoming macro calendar
    # ------------------------------------------------------------------

    def get_calendar(
        self,
        region: str | None = None,
        impact: str | None = None,
        days_ahead: int = 30,
    ) -> list[dict[str, Any]]:
        """Return upcoming central-bank and macro events with countdowns."""
        return self.calendar.get_upcoming(
            now_utc=self.clock(),
            region=region,
            impact=impact,
            days_ahead=days_ahead,
        )

    # ------------------------------------------------------------------
    # Manual/periodic ingestion refresh
    # ------------------------------------------------------------------

    async def refresh_all(self) -> dict[str, Any]:
        """Concurrently ingest RSS, SEC EDGAR, and FRED updates into DuckDB."""
        results = await asyncio.gather(
            self.rss_ingestor.fetch(),
            self.sec_fetcher.fetch(),
            self.fred_client.fetch_all(),
            return_exceptions=True,
        )

        warnings: list[str] = []
        pending: list[CatalystEvent | dict[str, Any]] = []
        sources_ok = 0
        labels = ("RSS", "SEC EDGAR", "FRED")
        for label, result in zip(labels, results, strict=True):
            if isinstance(result, BaseException):
                warnings.append(f"{label} ingestion failed: {result.__class__.__name__}.")
                continue
            if label == "FRED":
                snapshots, ok_count, source_warnings = result
                sources_ok += int(ok_count)
                warnings.extend(str(warning) for warning in source_warnings)
                tier = default_tier(self.settings)
                for snapshot in snapshots:
                    if isinstance(snapshot, FredSeriesSnapshot):
                        event = snapshot_to_catalyst_event(snapshot, tier=tier)
                    elif isinstance(snapshot, CatalystEvent):
                        event = snapshot
                    else:
                        continue
                    pending.append(event)
                continue
            events, ok_count, source_warnings = result
            sources_ok += int(ok_count)
            warnings.extend(str(warning) for warning in source_warnings)
            for event in events:
                if not isinstance(event, (CatalystEvent, dict)):
                    continue
                pending.append(event)

        ingested = len(pending)
        if pending:
            # Batch persistence runs DuckDB work off the event loop so the API
            # stays responsive while a refresh commits hundreds of filings.
            await asyncio.to_thread(self.store.upsert_catalysts, pending)

        return {
            "ingested_count": ingested,
            "sources_ok": sources_ok,
            "warnings": warnings,
        }


__all__ = [
    "EXTENDED_FRED_IDS",
    "PULSE_DRIVER_IDS",
    "PULSE_MARKET_DRIVERS",
    "MacroIntelligenceService",
    "MarketDriverSpec",
]

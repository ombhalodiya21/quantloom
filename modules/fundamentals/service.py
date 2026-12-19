"""FundamentalsService: 24h DuckDB VARIANT cache, providers, peer comparison."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from core.config import Settings, get_settings
from core.contracts import AssetClass, FundamentalSnapshot, Instrument, Provenance, utc_now
from core.registry import InstrumentRegistry, get_default_registry
from core.storage import MarketStore
from modules.fundamentals.forensic_engine import (
    compute_ratios,
    compute_valuation_bands,
    evaluate_forensic_flags,
)
from modules.fundamentals.normalize import (
    FinancialPeriod,
    FundamentalsPayload,
    KeyRatios,
    OwnershipSummary,
    PeerRow,
    band_for,
)
from modules.fundamentals.sec_xbrl_provider import SecXbrlProvider
from modules.fundamentals.yf_provider import (
    YFinanceFundamentalsProvider,
    YFinanceFundamentalsResult,
)

CACHE_TTL_SECONDS = 24 * 60 * 60
PUBLIC_REFRESH_COOLDOWN_SECONDS = 60.0
SUPPORTED_EQUITY_CLASSES = (AssetClass.INDIA_EQUITY, AssetClass.US_EQUITY)
NON_EQUITY_NOTE = (
    "Fundamentals & Forensic Quality apply to Indian and US Equities. "
    "Switch the active instrument to an NSE or US listed equity to view statements, "
    "forensic flags, and historical valuation bands."
)
INSIDER_CATEGORIES = frozenset({"ownership", "insider", "corporate_ownership", "promoter"})


class FundamentalsServiceError(Exception):
    """Domain error mapped to the API error envelope by ``app.py``."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True)
class FundamentalsResult:
    payload: FundamentalsPayload
    provenance: Provenance
    warnings: list[str]


@dataclass(frozen=True)
class PeerComparisonResult:
    rows: list[PeerRow]
    provenance: Provenance
    warnings: list[str]


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class FundamentalsService:
    """Orchestrate fundamental retrieval, forensic scoring, and DuckDB caching."""

    def __init__(
        self,
        store: MarketStore,
        registry: InstrumentRegistry | None = None,
        settings: Settings | None = None,
        *,
        sec_provider: SecXbrlProvider | None = None,
        yf_provider: YFinanceFundamentalsProvider | None = None,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self.store = store
        self.registry = registry or get_default_registry()
        self.settings = settings or get_settings()
        self.sec_provider = sec_provider or SecXbrlProvider(
            settings=self.settings, registry=self.registry
        )
        self.yf_provider = yf_provider or YFinanceFundamentalsProvider(
            registry=self.registry
        )
        self.clock = clock or utc_now
        self._monotonic = monotonic or time.monotonic
        self._last_refresh_monotonic: float | None = None

    # ------------------------------------------------------------------
    # Cache helpers
    # ------------------------------------------------------------------

    def _load_cached(
        self, canonical_id: str
    ) -> tuple[FundamentalsPayload, datetime, dict[str, Any]] | None:
        rows = self.store.get_fundamentals(canonical_id, limit=1)
        if not rows:
            return None
        row = rows[0]
        metrics = row.get("metrics")
        if not isinstance(metrics, dict):
            return None
        raw_payload = metrics.get("payload")
        if not isinstance(raw_payload, dict):
            return None
        try:
            payload = FundamentalsPayload.model_validate(raw_payload)
        except Exception:
            return None
        as_of = _parse_iso(row.get("as_of"))
        if as_of is None:
            return None
        return payload, as_of, row

    def _cache_is_fresh(self, as_of: datetime, now: datetime) -> bool:
        age = (now - as_of).total_seconds()
        return 0 <= age < CACHE_TTL_SECONDS

    def _cache_result(
        self,
        payload: FundamentalsPayload,
        as_of: datetime,
        *,
        started_at: float,
        freshness: str,
        warnings: list[str] | None = None,
    ) -> FundamentalsResult:
        latency = max(0.0, round((time.perf_counter() - started_at) * 1000.0, 3))
        provenance = Provenance(
            source="duckdb-cache",
            tier="cache",
            freshness=freshness,  # type: ignore[arg-type]
            fetched_at=as_of,
            latency_ms=latency,
        )
        return FundamentalsResult(
            payload=payload, provenance=provenance, warnings=list(warnings or [])
        )

    def _check_refresh_cooldown(self) -> None:
        if self.settings.mode != "public":
            return
        now = self._monotonic()
        if self._last_refresh_monotonic is None:
            return
        elapsed = now - self._last_refresh_monotonic
        if elapsed < PUBLIC_REFRESH_COOLDOWN_SECONDS:
            remaining = max(1, int(PUBLIC_REFRESH_COOLDOWN_SECONDS - elapsed))
            raise FundamentalsServiceError(
                429,
                "FUNDAMENTALS_REFRESH_COOLDOWN",
                f"Fundamentals refresh is cooling down; retry in {remaining}s.",
                retryable=True,
            )

    # ------------------------------------------------------------------
    # Upstream retrieval
    # ------------------------------------------------------------------

    async def _fetch_equity_data(
        self, canonical_id: str, asset_class: AssetClass
    ) -> tuple[
        list[FinancialPeriod],
        list[FinancialPeriod],
        str,
        str | None,
        YFinanceFundamentalsResult,
        list[str],
    ]:
        warnings: list[str] = []
        yf_result: YFinanceFundamentalsResult | None = None

        if asset_class is AssetClass.US_EQUITY:
            sec_result = await self.sec_provider.fetch(canonical_id)
            warnings.extend(sec_result.warnings)
            yf_result = await self.yf_provider.fetch(canonical_id)
            warnings.extend(yf_result.warnings)
            if sec_result.ok and (sec_result.annual or sec_result.quarterly):
                return (
                    sec_result.annual,
                    sec_result.quarterly,
                    "SEC EDGAR XBRL",
                    sec_result.currency,
                    yf_result,
                    warnings,
                )
            warnings.append(
                f"SEC XBRL statements unavailable for {canonical_id}; "
                "falling back to Yahoo Finance statements."
            )
            return (
                yf_result.annual,
                yf_result.quarterly,
                "Yahoo Finance",
                yf_result.currency,
                yf_result,
                warnings,
            )

        yf_result = await self.yf_provider.fetch(canonical_id)
        warnings.extend(yf_result.warnings)
        return (
            yf_result.annual,
            yf_result.quarterly,
            "Yahoo Finance",
            yf_result.currency,
            yf_result,
            warnings,
        )

    def _recent_insider_count(self, canonical_id: str, now: datetime) -> int:
        cutoff = now - timedelta(days=180)
        try:
            rows = self.store.query_catalysts(canonical_id=canonical_id, limit=200)
        except Exception:
            return 0
        count = 0
        for row in rows:
            category = str(row.get("category") or "").strip().lower()
            payload = row.get("payload")
            if not isinstance(payload, dict):
                payload = {}
            form = str(payload.get("form") or "").strip().upper()
            is_insider = (
                (category == "filing" and form == "4")
                or category in INSIDER_CATEGORIES
                or form == "4"
            )
            if not is_insider:
                continue
            occurred = _parse_iso(row.get("occurred_at"))
            if occurred is not None and occurred < cutoff:
                continue
            count += 1
        return count

    def _daily_bar_dicts(self, canonical_id: str) -> list[dict[str, Any]]:
        bars = self.store.get_bars(canonical_id, "1d", limit=1500)
        result: list[dict[str, Any]] = []
        for bar in bars:
            timestamp = _as_utc(bar.timestamp)
            result.append(
                {"date": timestamp.date().isoformat(), "close": float(bar.close)}
            )
        return result

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def get_fundamentals(
        self, canonical_id: str, *, refresh: bool = False
    ) -> FundamentalsResult:
        """Return fundamentals with a 24h DuckDB VARIANT cache and force refresh."""
        started_at = time.perf_counter()
        instrument = self.registry.get(canonical_id)
        if instrument is None:
            raise FundamentalsServiceError(
                404,
                "INSTRUMENT_NOT_FOUND",
                f"Instrument '{canonical_id}' was not found.",
            )

        now = _as_utc(self.clock())

        if instrument.asset_class not in SUPPORTED_EQUITY_CLASSES:
            payload = FundamentalsPayload(
                canonical_id=canonical_id,
                sector=instrument.sector,
                currency=instrument.currency,
                supported=False,
                note=NON_EQUITY_NOTE,
                annual_periods=[],
                quarterly_periods=[],
                key_ratios=KeyRatios(),
                forensic_flags=[],
                valuation_bands=[],
                ownership_summary=OwnershipSummary(note=NON_EQUITY_NOTE),
            )
            latency = max(0.0, round((time.perf_counter() - started_at) * 1000.0, 3))
            return FundamentalsResult(
                payload=payload,
                provenance=Provenance(
                    source="instrument-registry",
                    tier="cache",
                    freshness="cached",
                    fetched_at=now,
                    latency_ms=latency,
                ),
                warnings=[NON_EQUITY_NOTE],
            )

        cached = self._load_cached(canonical_id)
        if refresh:
            self._check_refresh_cooldown()
        if cached is not None and not refresh:
            payload, as_of, _ = cached
            if self._cache_is_fresh(as_of, now):
                return self._cache_result(
                    payload, as_of, started_at=started_at, freshness="cached"
                )

        # Refresh requested or cache is stale/absent: hit upstream providers.
        if refresh:
            self._last_refresh_monotonic = self._monotonic()

        try:
            (
                annual,
                quarterly,
                source_label,
                currency,
                yf_result,
                warnings,
            ) = await self._fetch_equity_data(canonical_id, instrument.asset_class)
        except FundamentalsServiceError:
            raise
        except Exception as exc:  # pragma: no cover - defensive isolation
            if cached is not None:
                payload, as_of, _ = cached
                return self._cache_result(
                    payload,
                    as_of,
                    started_at=started_at,
                    freshness="stale",
                    warnings=[
                        f"Fundamentals refresh failed ({exc.__class__.__name__}); "
                        "serving stale DuckDB cache."
                    ],
                )
            raise FundamentalsServiceError(
                503,
                "FUNDAMENTALS_UNAVAILABLE",
                f"Fundamental data for {canonical_id} is temporarily unavailable.",
                retryable=True,
            ) from None

        if not annual and not quarterly:
            if cached is not None:
                payload, as_of, _ = cached
                return self._cache_result(
                    payload,
                    as_of,
                    started_at=started_at,
                    freshness="stale",
                    warnings=warnings
                    + ["Serving stale DuckDB fundamentals cache."],
                )
            raise FundamentalsServiceError(
                503,
                "FUNDAMENTALS_UNAVAILABLE",
                f"Fundamental statements are unavailable for {canonical_id}.",
                retryable=True,
            )

        sector = instrument.sector or yf_result.sector
        currency = currency or instrument.currency or "USD"

        bar_dicts = self._daily_bar_dicts(canonical_id)
        if not bar_dicts:
            # When the market feed has not populated DuckDB bars yet (closed
            # session / fresh install), use the provider's 5Y daily closes for
            # historical valuation bands.
            bar_dicts = yf_result.price_history
        latest_price = yf_result.latest_price
        if latest_price is None and bar_dicts:
            latest_price = bar_dicts[-1]["close"]

        latest_annual = annual[-1] if annual else None
        latest_period = latest_annual or (quarterly[-1] if quarterly else None)

        shares = yf_result.shares_outstanding
        if shares is None and latest_period is not None:
            shares = latest_period.shares_outstanding

        net_debt: float | None = None
        if latest_annual is not None and latest_annual.total_debt is not None:
            net_debt = latest_annual.total_debt - (
                latest_annual.cash_and_equivalents or 0.0
            )

        ratios_dict = compute_ratios(annual, quarterly)
        key_ratios = KeyRatios(**ratios_dict)
        insider_count = self._recent_insider_count(canonical_id, now)
        forensic_flags = evaluate_forensic_flags(
            key_ratios, annual, sector, insider_count
        )
        valuation_bands = compute_valuation_bands(
            bar_dicts, annual, quarterly, latest_price, shares, net_debt
        )

        ownership_note = self._ownership_note(
            instrument.asset_class, source_label, yf_result
        )
        ownership_summary = OwnershipSummary(
            promoter_or_insider_pct=yf_result.promoter_or_insider_pct,
            institutional_pct=yf_result.institutional_pct,
            recent_insider_filings_count=insider_count,
            note=ownership_note,
        )

        payload = FundamentalsPayload(
            canonical_id=canonical_id,
            sector=sector,
            currency=currency,
            supported=True,
            note=None,
            annual_periods=annual[-5:],
            quarterly_periods=quarterly[-8:],
            key_ratios=key_ratios,
            forensic_flags=forensic_flags,
            valuation_bands=valuation_bands,
            ownership_summary=ownership_summary,
        )

        snapshot = FundamentalSnapshot(
            canonical_id=canonical_id,
            as_of=now,
            period=latest_period.period_end if latest_period is not None else None,
            metrics={
                "schema_version": 1,
                "source": source_label,
                "payload": payload.model_dump(mode="json"),
            },
            source=source_label,
        )
        await asyncio.to_thread(self.store.upsert_fundamentals, snapshot)

        latency = max(0.0, round((time.perf_counter() - started_at) * 1000.0, 3))
        provenance = Provenance(
            source=source_label,
            tier="free",
            freshness="delayed",
            fetched_at=now,
            latency_ms=latency,
        )
        return FundamentalsResult(
            payload=payload, provenance=provenance, warnings=warnings
        )

    def _ownership_note(
        self,
        asset_class: AssetClass,
        source_label: str,
        yf_result: YFinanceFundamentalsResult,
    ) -> str:
        parts: list[str] = []
        if asset_class is AssetClass.US_EQUITY and source_label == "SEC EDGAR XBRL":
            parts.append(
                "Statements from SEC EDGAR XBRL companyfacts; "
                "price and ownership from Yahoo Finance."
            )
        else:
            parts.append("Statements, price, and ownership from Yahoo Finance metadata.")
        if yf_result.promoter_or_insider_pct is None and yf_result.institutional_pct is None:
            parts.append("Insider/institutional ownership percentages are unavailable.")
        elif asset_class is AssetClass.INDIA_EQUITY:
            parts.append("Indian promoter holding is approximated by insider ownership metadata.")
        return " ".join(parts)

    def _row_from_payload(
        self,
        instrument: Instrument,
        payload: FundamentalsPayload,
        *,
        is_active: bool,
        cached: bool,
        as_of: str | None,
    ) -> PeerRow:
        ratios = payload.key_ratios
        pe_band = band_for(payload.valuation_bands, "PE")
        ev_band = band_for(payload.valuation_bands, "EV_EBITDA")
        return PeerRow(
            canonical_id=instrument.canonical_id,
            symbol=instrument.symbol,
            name=instrument.name,
            sector=payload.sector or instrument.sector,
            currency=payload.currency or instrument.currency,
            is_active=is_active,
            supported=payload.supported,
            as_of=as_of,
            cached=cached,
            roe_pct=ratios.roe_pct,
            roce_pct=ratios.roce_pct,
            debt_to_equity=ratios.debt_to_equity,
            cfo_to_pat_pct=ratios.cfo_to_pat_pct,
            revenue_cagr_3y_pct=ratios.revenue_cagr_3y_pct,
            pat_cagr_3y_pct=ratios.pat_cagr_3y_pct,
            pe=pe_band.current if pe_band is not None else None,
            ev_ebitda=ev_band.current if ev_band is not None else None,
            pe_zone=pe_band.zone if pe_band is not None else "na",
            ev_ebitda_zone=ev_band.zone if ev_band is not None else "na",
        )

    def _empty_peer_row(self, instrument: Instrument, *, is_active: bool) -> PeerRow:
        return PeerRow(
            canonical_id=instrument.canonical_id,
            symbol=instrument.symbol,
            name=instrument.name,
            sector=instrument.sector,
            currency=instrument.currency,
            is_active=is_active,
            supported=True,
            as_of=None,
            cached=False,
        )

    async def get_peer_comparison(self, canonical_id: str) -> PeerComparisonResult:
        """Side-by-side same-sector comparison using cached peer fundamentals."""
        started_at = time.perf_counter()
        instrument = self.registry.get(canonical_id)
        if instrument is None:
            raise FundamentalsServiceError(
                404,
                "INSTRUMENT_NOT_FOUND",
                f"Instrument '{canonical_id}' was not found.",
            )
        now = _as_utc(self.clock())

        if instrument.asset_class not in SUPPORTED_EQUITY_CLASSES:
            latency = max(0.0, round((time.perf_counter() - started_at) * 1000.0, 3))
            return PeerComparisonResult(
                rows=[],
                provenance=Provenance(
                    source="instrument-registry",
                    tier="cache",
                    freshness="cached",
                    fetched_at=now,
                    latency_ms=latency,
                ),
                warnings=[NON_EQUITY_NOTE],
            )

        peers = self.registry.list_peers(canonical_id)
        targets: list[Instrument] = [instrument, *peers]
        warnings: list[str] = []
        rows: list[PeerRow] = []

        self_cached = self._load_cached(canonical_id)
        if self_cached is None:
            try:
                self_result = await self.get_fundamentals(canonical_id)
                warnings.extend(self_result.warnings)
            except FundamentalsServiceError as exc:
                warnings.append(exc.message)

        for target in targets:
            is_active = target.canonical_id == canonical_id
            cached_row = self._load_cached(target.canonical_id)
            if cached_row is None:
                rows.append(self._empty_peer_row(target, is_active=is_active))
                continue
            payload, as_of, row = cached_row
            raw_as_of = row.get("as_of")
            rows.append(
                self._row_from_payload(
                    target,
                    payload,
                    is_active=is_active,
                    cached=True,
                    as_of=raw_as_of if isinstance(raw_as_of, str) else as_of.isoformat(),
                )
            )

        missing = sum(1 for row in rows if row.as_of is None)
        if missing:
            warnings.append(
                f"{missing} peer{'s' if missing != 1 else ''} have no cached fundamentals yet; "
                "open each symbol to populate the 24h DuckDB cache."
            )

        latency = max(0.0, round((time.perf_counter() - started_at) * 1000.0, 3))
        provenance = Provenance(
            source="duckdb-cache",
            tier="cache",
            freshness="cached",
            fetched_at=now,
            latency_ms=latency,
        )
        return PeerComparisonResult(
            rows=rows, provenance=provenance, warnings=warnings
        )


__all__ = [
    "CACHE_TTL_SECONDS",
    "NON_EQUITY_NOTE",
    "PUBLIC_REFRESH_COOLDOWN_SECONDS",
    "FundamentalsResult",
    "FundamentalsService",
    "FundamentalsServiceError",
    "PeerComparisonResult",
]

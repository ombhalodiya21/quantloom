"""Phase 8 service orchestration for Indian F&O chains and cash-market flow.

The service is the only layer allowed to coordinate the NSE provider, the
Parquet snapshot archive, the DuckDB contract master, and the pure analytics
helpers. FastAPI routes stay thin and only translate results into the standard
``ApiResponse`` envelope.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.calendar_master import ContractMaster
from core.calendar_master import MarketCalendar as CalendarMaster
from core.contracts import OptionContractSnapshot, utc_now
from modules.derivatives.analytics import (
    GexStrikePoint,
    OptionChainSummary,
    compute_chain_summary,
    compute_gex_profile,
)
from modules.derivatives.greeks import enrich_chain_greeks
from modules.derivatives.nse_chain_provider import BaseOptionChainProvider
from modules.derivatives.snapshot_store import FnOSnapshotStore

logger = logging.getLogger("quantloom.derivatives")

_CANONICAL_RE = re.compile(r"^[A-Z0-9_]+:[A-Z0-9._/-]+$")
_DEFAULT_VENUE = "NFO"


class OptionChainUnavailable(RuntimeError):
    """Raised when neither NSE nor the Parquet archive can serve a chain."""


class OptionChainPayload(OptionChainSummary):
    """API-facing option chain summary with provider/archive metadata."""

    model_config = ConfigDict(extra="forbid")

    available_expiries: list[date] = Field(default_factory=list)
    gex_points: list[GexStrikePoint] = Field(default_factory=list)
    source: str = "nse"
    delayed: bool = True
    snapshot_ts: datetime | None = None


class ChainServiceResult(BaseModel):
    """Chain payload plus provenance hints consumed by the route layer."""

    model_config = ConfigDict(extra="forbid")

    payload: OptionChainPayload
    source: str
    freshness: Literal["live", "delayed", "cached", "stale"]
    warnings: list[str] = Field(default_factory=list)


def normalize_underlying(underlying: str) -> str:
    """Return an uppercase canonical id, defaulting a bare symbol to ``NFO``."""
    raw = str(underlying or "").strip().upper()
    if not raw:
        raise ValueError("underlying must be a non-empty canonical id")
    canonical = raw if ":" in raw else f"{_DEFAULT_VENUE}:{raw}"
    if not _CANONICAL_RE.fullmatch(canonical):
        raise ValueError(f"Invalid canonical underlying: {underlying!r}")
    return canonical


def _parse_expiry(expiry: date | str | None) -> date | None:
    if expiry is None:
        return None
    if isinstance(expiry, datetime):
        return expiry.date()
    if isinstance(expiry, date):
        return expiry
    text = str(expiry).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


class IndiaDerivativesService:
    """Fetch, enrich, summarize, and archive NSE option chains."""

    def __init__(
        self,
        provider: BaseOptionChainProvider,
        snapshots: FnOSnapshotStore,
        contracts: ContractMaster,
        calendar: CalendarMaster,
        *,
        risk_free_rate: float = 0.065,
        snapshot_min_interval_sec: int = 300,
    ) -> None:
        self.provider = provider
        self.snapshots = snapshots
        self.contracts = contracts
        self.calendar = calendar
        self.risk_free_rate = float(risk_free_rate)
        self.snapshot_min_interval_sec = max(0, int(snapshot_min_interval_sec))

    # ------------------------------------------------------------------
    # Expiries
    # ------------------------------------------------------------------

    def _calendar_expiries(self, canonical: str, count: int = 8) -> list[date]:
        try:
            raw = self.calendar.get_upcoming_expiries(
                canonical, utc_now().date(), count
            )
        except ValueError:
            return []
        expiries: list[date] = []
        for item in raw:
            parsed = _parse_expiry(item.get("expiry_date"))
            if parsed is not None:
                expiries.append(parsed)
        return expiries

    def _resolve_expiry(
        self,
        canonical: str,
        requested: date | str | None,
        provider_expiries: list[date],
    ) -> date | None:
        explicit = _parse_expiry(requested)
        if explicit is not None:
            return explicit
        if provider_expiries:
            return provider_expiries[0]
        calendar_expiries = self._calendar_expiries(canonical)
        return calendar_expiries[0] if calendar_expiries else None

    # ------------------------------------------------------------------
    # Chain
    # ------------------------------------------------------------------

    async def get_chain(
        self,
        underlying: str,
        expiry: date | str | None = None,
        *,
        persist_snapshot: bool = True,
    ) -> ChainServiceResult:
        """Return a fully enriched chain, falling back to the last snapshot."""
        canonical = normalize_underlying(underlying)
        warnings: list[str] = []
        source = "nse"
        freshness: Literal["live", "delayed", "cached", "stale"] = "delayed"
        snapshot_ts: datetime | None = None
        available: list[date] = []

        contracts: list[OptionContractSnapshot] = []
        spot = 0.0
        resolved_expiry: date | None = None
        delayed = True

        try:
            result = await self.provider.fetch_chain(canonical, expiry)
            contracts = list(result.contracts)
            spot = float(result.spot or 0.0)
            available = list(result.available_expiries)
            resolved_expiry = result.expiry
            delayed = bool(result.delayed)
            if result.source != "nse":
                source = result.source
        except Exception as exc:  # noqa: BLE001 - provider outage must fall back
            warnings.append(
                f"NSE option chain unavailable ({exc}); serving the latest "
                "archived snapshot."
            )
            source = "parquet-snapshot"
            freshness = "stale"
            (
                contracts,
                snapshot_ts,
                spot,
            ) = self.snapshots.load_latest_snapshot_with_meta(
                canonical, str(expiry) if expiry is not None else None
            )
            if not contracts and expiry is not None:
                # Last resort: serve the newest archived expiry for this underlying.
                contracts, snapshot_ts, spot = (
                    self.snapshots.load_latest_snapshot_with_meta(canonical, None)
                )
                if contracts:
                    warnings.append(
                        "Archived snapshot is for expiry "
                        f"{contracts[0].expiry.isoformat()}, not requested {expiry}."
                    )
            spot = float(spot or 0.0)
            if contracts:
                resolved_expiry = contracts[0].expiry
                available = sorted({contract.expiry for contract in contracts})

        if not contracts:
            raise OptionChainUnavailable(
                f"No option chain is available for {canonical}. "
                "NSE is unreachable and no Parquet snapshot is archived."
            )

        if resolved_expiry is None:
            resolved_expiry = self._resolve_expiry(canonical, expiry, available)
        if resolved_expiry is None:
            raise OptionChainUnavailable(
                f"Unable to resolve an expiry for {canonical}."
            )

        if not available:
            available = sorted({contract.expiry for contract in contracts})
        if not available:
            available = self._calendar_expiries(canonical)
        available = sorted({item for item in available if isinstance(item, date)})

        if spot <= 0:
            spot = self._fallback_spot(contracts)

        now = utc_now()
        enriched = enrich_chain_greeks(
            contracts,
            spot,
            resolved_expiry,
            now,
            risk_free_rate=self.risk_free_rate,
        )
        lot_size = self.contracts.get_lot_size(canonical, resolved_expiry)
        summary = compute_chain_summary(
            enriched, spot, lot_size, resolved_expiry
        )
        gex_profile = compute_gex_profile(enriched, spot, lot_size)

        if persist_snapshot and freshness != "stale":
            try:
                saved = self.snapshots.save_snapshot(
                    canonical,
                    resolved_expiry.isoformat(),
                    now,
                    enriched,
                    self.snapshot_min_interval_sec,
                    spot=spot,
                )
                if not saved:
                    logger.debug("Snapshot deduplicated for %s", canonical)
            except (OSError, ValueError) as exc:  # archive failure must not break
                logger.warning("Unable to persist %s snapshot: %s", canonical, exc)
                warnings.append(
                    "Option-chain snapshot could not be archived locally."
                )

        summary_data = summary.model_dump()
        summary_data["underlying"] = canonical
        payload = OptionChainPayload(
            **summary_data,
            available_expiries=available,
            gex_points=gex_profile["points"],  # type: ignore[arg-type]
            source=source,
            delayed=delayed,
            snapshot_ts=snapshot_ts,
        )

        return ChainServiceResult(
            payload=payload,
            source=source,
            freshness=freshness,
            warnings=warnings,
        )

    @staticmethod
    def _fallback_spot(contracts: list[OptionContractSnapshot]) -> float:
        strikes = sorted({float(contract.strike) for contract in contracts})
        if not strikes:
            return 0.0
        middle = len(strikes) // 2
        if len(strikes) % 2 == 1:
            return strikes[middle]
        return (strikes[middle - 1] + strikes[middle]) / 2.0

    # ------------------------------------------------------------------
    # Snapshot index
    # ------------------------------------------------------------------

    def list_snapshot_timestamps(
        self,
        underlying: str,
        trade_date: date | str | None = None,
    ) -> list[str]:
        """Return archived snapshot timestamps for one underlying/date."""
        canonical = normalize_underlying(underlying)
        resolved = _parse_expiry(trade_date) or utc_now().date()
        return self.snapshots.list_snapshot_timestamps(canonical, resolved)

    def snapshot_latency_ms(self, started_at: float) -> float:
        """Return rounded elapsed milliseconds for provenance metadata."""
        return max(0.0, round((time.perf_counter() - started_at) * 1000.0, 3))


__all__ = [
    "ChainServiceResult",
    "IndiaDerivativesService",
    "OptionChainPayload",
    "OptionChainUnavailable",
    "normalize_underlying",
]

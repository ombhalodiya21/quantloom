"""FRED macro series fetcher (single-series CSV free mode + optional BYO API)."""

from __future__ import annotations

import asyncio
import csv
import io
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from datetime import time as dt_time
from typing import Any
from urllib.parse import urlencode

import httpx

from core.config import Settings, get_settings
from core.contracts import CatalystEvent

FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_API_URL = "https://api.stlouisfed.org/fred/series/observations"
FRED_MIN_INTERVAL_SECONDS = 1.0
DEFAULT_START_DATE = "2024-01-01"


@dataclass(frozen=True)
class FredSeriesSpec:
    """Metadata for one supported FRED series."""

    series_id: str
    canonical_id: str
    label: str
    name: str
    unit: str
    decimals: int = 2


FRED_SERIES: dict[str, FredSeriesSpec] = {
    "DGS10": FredSeriesSpec(
        series_id="DGS10",
        canonical_id="FRED:DGS10",
        label="US 10Y",
        name="US 10-Year Treasury Yield",
        unit="%",
    ),
    "DGS2": FredSeriesSpec(
        series_id="DGS2",
        canonical_id="FRED:DGS2",
        label="US 2Y",
        name="US 2-Year Treasury Yield",
        unit="%",
    ),
    "T10Y2Y": FredSeriesSpec(
        series_id="T10Y2Y",
        canonical_id="FRED:T10Y2Y",
        label="10Y-2Y",
        name="10Y-2Y Treasury Yield Spread",
        unit="%",
    ),
    "CPIAUCSL": FredSeriesSpec(
        series_id="CPIAUCSL",
        canonical_id="FRED:CPIAUCSL",
        label="US CPI",
        name="US Consumer Price Index (CPI)",
        unit="index",
    ),
    "FEDFUNDS": FredSeriesSpec(
        series_id="FEDFUNDS",
        canonical_id="FRED:FEDFUNDS",
        label="FEDFUNDS",
        name="Effective Federal Funds Rate",
        unit="%",
    ),
}

PRIMARY_SERIES_IDS: tuple[str, ...] = ("DGS10", "DGS2", "T10Y2Y", "CPIAUCSL", "FEDFUNDS")


@dataclass(frozen=True)
class FredObservation:
    """One dated FRED observation (missing ``.`` cells become ``None``)."""

    date: date
    value: float | None


@dataclass
class FredSeriesSnapshot:
    """Latest/previous observation and delta for a FRED series."""

    series_id: str
    canonical_id: str
    label: str
    name: str
    unit: str
    latest: float | None
    previous: float | None
    delta: float | None
    change_pct: float | None
    observed_at: str | None
    previous_observed_at: str | None
    observations_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "series_id": self.series_id,
            "canonical_id": self.canonical_id,
            "label": self.label,
            "name": self.name,
            "unit": self.unit,
            "latest": self.latest,
            "previous": self.previous,
            "delta": self.delta,
            "change_pct": self.change_pct,
            "observed_at": self.observed_at,
            "previous_observed_at": self.previous_observed_at,
            "observations_count": self.observations_count,
        }


def build_fred_csv_url(series_id: str, start_date: str | date = DEFAULT_START_DATE) -> str:
    """Build the free-mode fredgraph.csv URL for exactly ONE series id."""
    start = start_date.isoformat() if isinstance(start_date, date) else str(start_date)
    query = urlencode({"id": series_id, "cosd": start})
    return f"{FRED_CSV_URL}?{query}"


def parse_fred_csv(csv_text: str) -> list[FredObservation]:
    """Parse ``observation_date,SERIES`` CSV rows, mapping ``.`` to ``None``."""
    if not csv_text or not csv_text.strip():
        return []
    observations: list[FredObservation] = []
    reader = csv.reader(io.StringIO(csv_text.strip()))
    rows = list(reader)
    if not rows:
        return []
    for row in rows:
        if len(row) < 2:
            continue
        date_token = row[0].strip()
        value_token = row[1].strip()
        if not date_token or date_token.lower() == "observation_date":
            continue
        try:
            observation_date = date.fromisoformat(date_token)
        except ValueError:
            continue
        if value_token in {"", ".", "NA", "NaN", "null"}:
            value: float | None = None
        else:
            try:
                value = float(value_token)
            except ValueError:
                value = None
        observations.append(FredObservation(date=observation_date, value=value))
    return observations


def build_snapshot(
    series_id: str,
    observations: Iterable[FredObservation],
) -> FredSeriesSnapshot:
    """Compute latest/previous/delta from parsed observations."""
    spec = FRED_SERIES.get(
        series_id,
        FredSeriesSpec(
            series_id=series_id,
            canonical_id=f"FRED:{series_id}",
            label=series_id,
            name=series_id,
            unit="",
        ),
    )
    ordered = sorted(observations, key=lambda item: item.date)
    valid = [item for item in ordered if item.value is not None]
    latest_obs = valid[-1] if valid else None
    previous_obs = valid[-2] if len(valid) >= 2 else None
    latest = round(latest_obs.value, 4) if latest_obs and latest_obs.value is not None else None
    previous = (
        round(previous_obs.value, 4) if previous_obs and previous_obs.value is not None else None
    )
    delta: float | None = None
    change_pct: float | None = None
    if latest is not None and previous is not None:
        delta = round(latest - previous, 4)
        if previous != 0:
            change_pct = round((delta / previous) * 100.0, 4)
    return FredSeriesSnapshot(
        series_id=series_id,
        canonical_id=spec.canonical_id,
        label=spec.label,
        name=spec.name,
        unit=spec.unit,
        latest=latest,
        previous=previous,
        delta=delta,
        change_pct=change_pct,
        observed_at=latest_obs.date.isoformat() if latest_obs else None,
        previous_observed_at=previous_obs.date.isoformat() if previous_obs else None,
        observations_count=len(ordered),
    )


def snapshot_to_catalyst_event(
    snapshot: FredSeriesSnapshot, *, tier: str = "free"
) -> CatalystEvent:
    """Wrap a FRED snapshot as a DuckDB-cacheable ``macro_series`` catalyst."""
    payload = snapshot.to_dict()
    payload.update(
        {
            "category": "macro_series",
            "impact": "high" if snapshot.series_id in {"DGS10", "DGS2", "T10Y2Y"} else "medium",
            "tier": tier,
            "region": "US",
        }
    )
    occurred_at: datetime
    if snapshot.observed_at:
        occurred_at = datetime.combine(
            date.fromisoformat(snapshot.observed_at), dt_time.min, tzinfo=UTC
        )
    else:
        occurred_at = datetime.now(UTC)
    return CatalystEvent(
        id=f"fred:{snapshot.series_id}",
        canonical_ids=[snapshot.canonical_id],
        category="macro_series",
        title=f"{snapshot.name}: {snapshot.latest}",
        summary=(
            f"Latest {snapshot.latest} vs previous {snapshot.previous} "
            f"(delta {snapshot.delta})."
        ),
        occurred_at=occurred_at,
        source="FRED",
        source_url=f"https://fred.stlouisfed.org/series/{snapshot.series_id}",
        payload=payload,
    )


class FredClient:
    """Async FRED fetcher enforcing one series id per request and 1s spacing."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 20.0,
        start_date: str | date = DEFAULT_START_DATE,
        min_interval: float = FRED_MIN_INTERVAL_SECONDS,
        series_ids: Iterable[str] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        self.settings = settings or get_settings()
        self.transport = transport
        self.timeout = float(timeout)
        self.start_date = start_date
        self.min_interval = max(0.0, float(min_interval))
        self.series_ids = tuple(series_ids) if series_ids is not None else PRIMARY_SERIES_IDS
        self._clock = clock
        self._sleep = sleep
        self._setup_request_params()
        self._next_allowed = 0.0

    def _setup_request_params(self) -> None:
        self.headers = {
            "User-Agent": self.settings.sec_user_agent,
            "Accept": "text/csv, application/json, */*",
        }

    async def _pace(self) -> None:
        if self.min_interval <= 0.0:
            return
        now = self._clock()
        wait = max(0.0, self._next_allowed - now)
        if wait > 0:
            await self._sleep(wait)
            now = self._clock()
        self._next_allowed = now + self.min_interval

    async def _request_observations(
        self,
        client: httpx.AsyncClient,
        series_id: str,
    ) -> list[FredObservation]:
        start = (
            self.start_date.isoformat()
            if isinstance(self.start_date, date)
            else str(self.start_date)
        )
        api_key = self.settings.fred_api_key
        if api_key:
            response = await client.get(
                FRED_API_URL,
                params={
                    "series_id": series_id,
                    "api_key": api_key,
                    "file_type": "json",
                    "observation_start": start,
                },
            )
            response.raise_for_status()
            payload = response.json()
            observations: list[FredObservation] = []
            for item in payload.get("observations", []) if isinstance(payload, dict) else []:
                if not isinstance(item, dict):
                    continue
                raw_date = str(item.get("date") or "").strip()
                raw_value = item.get("value")
                if not raw_date:
                    continue
                try:
                    observation_date = date.fromisoformat(raw_date)
                except ValueError:
                    continue
                if raw_value in {None, "", "."}:
                    value: float | None = None
                else:
                    try:
                        value = float(raw_value)
                    except (TypeError, ValueError):
                        value = None
                observations.append(FredObservation(date=observation_date, value=value))
            return observations

        url = build_fred_csv_url(series_id, start)
        response = await client.get(url)
        response.raise_for_status()
        return parse_fred_csv(response.text)

    async def _fetch_with_client(
        self,
        client: httpx.AsyncClient,
        series_id: str,
    ) -> FredSeriesSnapshot:
        await self._pace()
        observations = await self._request_observations(client, series_id)
        return build_snapshot(series_id, observations)

    async def fetch_series(self, series_id: str) -> FredSeriesSnapshot:
        """Fetch a single FRED series snapshot."""
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=True,
            headers=self.headers,
            transport=self.transport,
        ) as client:
            return await self._fetch_with_client(client, series_id)

    async def fetch_all(
        self,
        series_ids: Iterable[str] | None = None,
    ) -> tuple[list[FredSeriesSnapshot], int, list[str]]:
        """Fetch every configured series sequentially with error isolation.

        Returns ``(snapshots, sources_ok, warnings)``.
        """
        targets = list(series_ids) if series_ids is not None else list(self.series_ids)
        if not targets:
            return [], 0, []
        snapshots: list[FredSeriesSnapshot] = []
        warnings: list[str] = []
        sources_ok = 0
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=True,
            headers=self.headers,
            transport=self.transport,
        ) as client:
            for series_id in targets:
                try:
                    snapshot = await self._fetch_with_client(client, series_id)
                except httpx.TimeoutException:
                    warnings.append(f"FRED series '{series_id}' timed out.")
                    continue
                except httpx.HTTPError as exc:
                    warnings.append(
                        f"FRED series '{series_id}' request failed: {exc.__class__.__name__}."
                    )
                    continue
                except Exception as exc:  # pragma: no cover - defensive isolation
                    warnings.append(
                        f"FRED series '{series_id}' failed: {exc.__class__.__name__}."
                    )
                    continue
                sources_ok += 1
                snapshots.append(snapshot)
        return snapshots, sources_ok, warnings


def default_tier(settings: Settings) -> str:
    return "byo_api" if settings.fred_api_key else "free"


__all__ = [
    "DEFAULT_START_DATE",
    "FRED_API_URL",
    "FRED_CSV_URL",
    "FRED_MIN_INTERVAL_SECONDS",
    "FRED_SERIES",
    "PRIMARY_SERIES_IDS",
    "FredClient",
    "FredObservation",
    "FredSeriesSnapshot",
    "FredSeriesSpec",
    "build_fred_csv_url",
    "build_snapshot",
    "default_tier",
    "parse_fred_csv",
    "snapshot_to_catalyst_event",
]

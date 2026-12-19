"""SEC EDGAR submissions fetcher with strict rate limiting and User-Agent."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

import httpx

from core.config import Settings, get_settings
from core.contracts import CatalystEvent, utc_now
from core.registry import InstrumentRegistry, get_default_registry
from modules.macro.deduplicator import classify_impact, compute_event_id

SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik10}.json"
SEC_ALLOWED_FORMS = frozenset({"4", "8-K", "10-Q", "10-K"})
SEC_MAX_REQUESTS_PER_SECOND = 8.0

# Core US registry tickers mapped to zero-padded 10-digit SEC CIKs.
SEC_TICKER_CIKS: dict[str, str] = {
    "US:NVDA": "0001045810",
    "US:AAPL": "0000320193",
    "US:MSFT": "0000789019",
    "US:SPY": "0000884394",
    "US:QQQ": "0001067839",
}


class SecRateLimiter:
    """Serialize SEC requests to at most ``max_per_second`` (capped at 8)."""

    def __init__(
        self,
        max_per_second: float = SEC_MAX_REQUESTS_PER_SECOND,
        *,
        clock: Any = time.monotonic,
        sleep: Any = asyncio.sleep,
    ) -> None:
        self.max_per_second = max(0.1, min(float(max_per_second), SEC_MAX_REQUESTS_PER_SECOND))
        self._interval = 1.0 / self.max_per_second
        self._clock = clock
        self._sleep = sleep
        self._lock = asyncio.Lock()
        self._next_allowed = 0.0

    async def acquire(self) -> None:
        async with self._lock:
            now = self._clock()
            wait = max(0.0, self._next_allowed - now)
            if wait > 0:
                await self._sleep(wait)
                now = self._clock()
            self._next_allowed = max(now, self._next_allowed) + self._interval


def submissions_url(cik10: str) -> str:
    """Build the official submissions JSON URL for a 10-digit CIK."""
    return SEC_SUBMISSIONS_URL.format(cik10=cik10)


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def parse_submissions(
    payload: Any,
    *,
    canonical_id: str,
    symbol: str,
    cik10: str,
    max_filings: int = 10,
    registry: InstrumentRegistry | None = None,
) -> list[CatalystEvent]:
    """Parse recent SEC submissions into CatalystEvent records."""
    _ = registry
    if not isinstance(payload, dict):
        return []
    filings = payload.get("filings")
    if not isinstance(filings, dict):
        return []
    recent = filings.get("recent")
    if not isinstance(recent, dict):
        return []

    forms = _as_list(recent.get("form"))
    accessions = _as_list(recent.get("accessionNumber"))
    filing_dates = _as_list(recent.get("filingDate"))
    primary_docs = _as_list(recent.get("primaryDocument"))
    descriptions = _as_list(recent.get("primaryDocDescription"))
    report_dates = _as_list(recent.get("reportDate"))
    acceptance_times = _as_list(recent.get("acceptanceDateTime"))

    def at(values: list[Any], index: int) -> Any:
        return values[index] if index < len(values) else None

    events: list[CatalystEvent] = []
    cik_int = str(int(cik10)) if cik10.isdigit() else cik10
    for index, raw_form in enumerate(forms):
        form = str(raw_form or "").strip().upper()
        if form not in SEC_ALLOWED_FORMS:
            continue
        if len(events) >= max_filings:
            break
        accession = str(at(accessions, index) or "").strip()
        filing_date = str(at(filing_dates, index) or "").strip()
        primary_document = str(at(primary_docs, index) or "").strip()
        description = str(at(descriptions, index) or "").strip()
        report_date = str(at(report_dates, index) or "").strip()
        accepted_raw = str(at(acceptance_times, index) or "").strip()
        if not accession or not filing_date:
            continue

        occurred_at = _filing_datetime(filing_date, accepted_raw)
        accession_compact = accession.replace("-", "")
        source_url = (
            f"https://www.sec.gov/Archives/edgar/data/{cik_int}/"
            f"{accession_compact}/{primary_document}"
            if primary_document
            else f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession_compact}/"
        )
        title = f"{symbol} filed Form {form} on {filing_date}"
        if description:
            title = f"{symbol} Form {form}: {description}"
        impact = classify_impact(title, "filing")
        if form == "4":
            impact = "low"
        elif form in {"8-K", "10-Q", "10-K"}:
            impact = "high" if form in {"8-K", "10-Q", "10-K"} else impact
        payload_dict: dict[str, Any] = {
            "form": form,
            "accession": accession,
            "filing_date": filing_date,
            "report_date": report_date or None,
            "primary_document": primary_document or None,
            "cik": cik10,
            "ticker": symbol,
            "region": "US",
            "impact": impact,
            "category": "filing",
            "feed_id": "sec-edgar",
        }
        events.append(
            CatalystEvent(
                id=compute_event_id(source_url, f"{canonical_id} {form} {accession}"),
                canonical_ids=[canonical_id],
                category="filing",
                title=title,
                summary=description or f"SEC Form {form} filing for {symbol}.",
                occurred_at=occurred_at,
                source="SEC EDGAR",
                source_url=source_url,
                payload=payload_dict,
            )
        )
    return events


def _filing_datetime(filing_date: str, accepted_raw: str) -> datetime:
    if accepted_raw:
        try:
            parsed = datetime.fromisoformat(accepted_raw.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(filing_date).replace(tzinfo=UTC)
    except ValueError:
        return utc_now()


class SecEdgarFetcher:
    """Fetch recent SEC filings for core US registry tickers."""

    def __init__(
        self,
        settings: Settings | None = None,
        registry: InstrumentRegistry | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 8.0,
        max_per_second: float = SEC_MAX_REQUESTS_PER_SECOND,
        ticker_ciks: dict[str, str] | None = None,
        rate_limiter: SecRateLimiter | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.registry = registry or get_default_registry()
        self.transport = transport
        self.timeout = float(timeout)
        self.ticker_ciks = dict(ticker_ciks or SEC_TICKER_CIKS)
        self.rate_limiter = rate_limiter or SecRateLimiter(max_per_second)

    async def _fetch_ticker(
        self,
        client: httpx.AsyncClient,
        canonical_id: str,
        cik10: str,
        max_filings: int,
    ) -> tuple[list[CatalystEvent], str | None]:
        instrument = self.registry.get(canonical_id)
        symbol = instrument.symbol if instrument is not None else canonical_id.split(":")[-1]
        url = submissions_url(cik10)
        await self.rate_limiter.acquire()
        try:
            response = await client.get(
                url,
                headers={"User-Agent": self.settings.sec_user_agent},
            )
            response.raise_for_status()
        except httpx.TimeoutException:
            return [], f"SEC EDGAR request for {symbol} timed out."
        except httpx.HTTPError as exc:
            return [], f"SEC EDGAR request for {symbol} failed: {exc.__class__.__name__}."
        except Exception as exc:  # pragma: no cover - defensive isolation
            return [], f"SEC EDGAR request for {symbol} failed: {exc.__class__.__name__}."
        try:
            payload = response.json()
        except ValueError:
            return [], f"SEC EDGAR returned invalid JSON for {symbol}."
        return (
            parse_submissions(
                payload,
                canonical_id=canonical_id,
                symbol=symbol,
                cik10=cik10,
                max_filings=max_filings,
                registry=self.registry,
            ),
            None,
        )

    async def fetch(
        self,
        tickers: Iterable[str] | None = None,
        *,
        max_filings: int = 10,
    ) -> tuple[list[CatalystEvent], int, list[str]]:
        """Fetch recent filings for each mapped ticker, isolating failures."""
        targets = list(tickers) if tickers is not None else list(self.ticker_ciks)
        pairs = [
            (canonical_id, self.ticker_ciks[canonical_id])
            for canonical_id in targets
            if canonical_id in self.ticker_ciks
        ]
        if not pairs:
            return [], 0, []

        headers = {
            "User-Agent": self.settings.sec_user_agent,
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
        }
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=True,
            headers=headers,
            transport=self.transport,
        ) as client:
            results = await asyncio.gather(
                *(
                    self._fetch_ticker(client, canonical_id, cik10, max_filings)
                    for canonical_id, cik10 in pairs
                ),
                return_exceptions=True,
            )

        events: list[CatalystEvent] = []
        warnings: list[str] = []
        sources_ok = 0
        for (canonical_id, _), result in zip(pairs, results, strict=True):
            if isinstance(result, BaseException):
                warnings.append(
                    f"SEC EDGAR request for {canonical_id} failed: {result.__class__.__name__}."
                )
                continue
            ticker_events, warning = result
            if warning:
                warnings.append(warning)
                continue
            sources_ok += 1
            events.extend(ticker_events)
        return events, sources_ok, warnings


__all__ = [
    "SEC_ALLOWED_FORMS",
    "SEC_MAX_REQUESTS_PER_SECOND",
    "SEC_TICKER_CIKS",
    "SecEdgarFetcher",
    "SecRateLimiter",
    "parse_submissions",
    "submissions_url",
]

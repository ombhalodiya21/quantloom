"""Async RSS/Atom ingestion for NSE, RBI, Fed, and global market feeds."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import feedparser
import httpx

from core.config import Settings, get_settings
from core.contracts import CatalystEvent, utc_now
from core.registry import InstrumentRegistry, get_default_registry
from modules.macro.deduplicator import (
    classify_impact,
    compute_event_id,
    strip_html,
    tag_entities,
)

RSS_TIMEOUT_SECONDS = 8.0


@dataclass(frozen=True)
class RssSource:
    """One curated RSS feed definition from ``data/rss_sources.json``."""

    id: str
    name: str
    url: str
    category: str
    region: str
    enabled: bool = True
    timezone: str = "UTC"


def resolve_data_file(settings: Settings | None, filename: str) -> Path:
    """Locate a bundled data file in ``settings.data_dir`` or the repo ``data/``."""
    if settings is not None:
        candidate = Path(settings.data_dir) / filename
        if candidate.is_file():
            return candidate
    repo_root = Path(__file__).resolve().parents[2]
    return repo_root / "data" / filename


def load_rss_sources(
    settings: Settings | None = None,
    *,
    path: str | Path | None = None,
) -> list[RssSource]:
    """Load the curated RSS source catalog."""
    source_path = Path(path) if path is not None else resolve_data_file(
        settings or get_settings(), "rss_sources.json"
    )
    raw = json.loads(source_path.read_text(encoding="utf-8"))
    entries = raw.get("sources", raw) if isinstance(raw, dict) else raw
    sources: list[RssSource] = []
    for entry in entries:
        sources.append(
            RssSource(
                id=str(entry["id"]),
                name=str(entry["name"]),
                url=str(entry["url"]),
                category=str(entry.get("category", "news")).lower(),
                region=str(entry.get("region", "GLOBAL")).upper(),
                enabled=bool(entry.get("enabled", True)),
                timezone=str(entry.get("timezone", "UTC")),
            )
        )
    return sources


_NAIVE_RSS_FORMATS = (
    "%d-%b-%Y %H:%M:%S",
    "%d %b %Y %H:%M:%S",
    "%b %d, %Y %H:%M:%S",
)


def _source_tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _entry_datetime(entry: Any, timezone: str = "UTC") -> datetime:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        # Check raw keys first: FeedParserDict falls back from updated to
        # published with a DeprecationWarning when the key is absent.
        if key not in entry.keys():
            continue
        parsed = entry.get(key)
        if parsed:
            try:
                return datetime(*parsed[:6], tzinfo=UTC)
            except (TypeError, ValueError):
                continue
    for key in ("published", "updated"):
        raw = entry.get(key)
        if raw:
            value = str(raw).strip()
            try:
                parsed_dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if parsed_dt.tzinfo is None:
                    return parsed_dt.replace(tzinfo=_source_tz(timezone)).astimezone(UTC)
                return parsed_dt.astimezone(UTC)
            except ValueError:
                pass
            for fmt in _NAIVE_RSS_FORMATS:
                try:
                    naive = datetime.strptime(value, fmt)
                except ValueError:
                    continue
                return naive.replace(tzinfo=_source_tz(timezone)).astimezone(UTC)
    return utc_now()


def _attachment_url(entry: Any) -> str | None:
    links = getattr(entry, "links", None) or []
    for link in links:
        if not isinstance(link, dict):
            continue
        href = str(link.get("href") or "").strip()
        if not href:
            continue
        rel = str(link.get("rel") or "").lower()
        link_type = str(link.get("type") or "").lower()
        if rel == "enclosure" or "pdf" in link_type or href.lower().endswith(".pdf"):
            return href
    enclosures = entry.get("enclosures") if hasattr(entry, "get") else None
    if enclosures:
        for enclosure in enclosures:
            href = str(enclosure.get("href") or "").strip()
            if href:
                return href
    return None


def _entry_to_event(
    entry: Any,
    source: RssSource,
    registry: InstrumentRegistry,
) -> CatalystEvent | None:
    title = strip_html(str(entry.get("title") or ""))
    if not title:
        return None
    link = str(entry.get("link") or "").strip() or source.url
    summary = strip_html(str(entry.get("summary") or entry.get("description") or ""))
    attachment_url = _attachment_url(entry)
    canonical_ids = tag_entities(f"{title} {summary}", registry)
    occurred_at = _entry_datetime(entry, source.timezone)
    category = source.category or "news"
    impact = classify_impact(title, category)
    event_id = compute_event_id(link, title)
    payload: dict[str, Any] = {
        "feed_id": source.id,
        "summary": summary,
        "attachment_url": attachment_url,
        "region": source.region,
        "impact": impact,
        "category": category,
        "published": occurred_at.isoformat().replace("+00:00", "Z"),
    }
    return CatalystEvent(
        id=event_id,
        canonical_ids=canonical_ids,
        category=category,
        title=title,
        summary=summary or None,
        occurred_at=occurred_at,
        source=source.name,
        source_url=link,
        payload=payload,
    )


class RssIngestor:
    """Fetch and normalize enabled RSS feeds with per-feed error isolation."""

    def __init__(
        self,
        registry: InstrumentRegistry | None = None,
        settings: Settings | None = None,
        *,
        timeout: float = RSS_TIMEOUT_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,
        sources_path: str | Path | None = None,
    ) -> None:
        self.registry = registry or get_default_registry()
        self.settings = settings or get_settings()
        self.timeout = float(timeout)
        self.transport = transport
        self.sources = load_rss_sources(self.settings, path=sources_path)

    def enabled_sources(self, sources: Iterable[RssSource] | None = None) -> list[RssSource]:
        pool = list(sources) if sources is not None else list(self.sources)
        return [source for source in pool if source.enabled]

    async def _fetch_source(
        self,
        client: httpx.AsyncClient,
        source: RssSource,
    ) -> tuple[list[CatalystEvent], str | None]:
        try:
            response = await client.get(source.url)
            response.raise_for_status()
        except httpx.TimeoutException:
            return [], f"RSS feed '{source.id}' timed out after {self.timeout:.1f}s."
        except httpx.HTTPError as exc:
            return [], f"RSS feed '{source.id}' request failed: {exc.__class__.__name__}."
        except Exception as exc:  # pragma: no cover - defensive isolation
            return [], f"RSS feed '{source.id}' failed: {exc.__class__.__name__}."

        try:
            parsed = feedparser.parse(response.text)
        except Exception as exc:
            return [], f"RSS feed '{source.id}' could not be parsed: {exc.__class__.__name__}."

        entries = list(getattr(parsed, "entries", []) or [])
        if not entries and getattr(parsed, "bozo", False):
            return [], f"RSS feed '{source.id}' returned malformed XML."

        events: list[CatalystEvent] = []
        seen_ids: set[str] = set()
        for entry in entries:
            event = _entry_to_event(entry, source, self.registry)
            if event is None or event.id in seen_ids:
                continue
            seen_ids.add(event.id)
            events.append(event)
        return events, None

    async def fetch(
        self,
        sources: Iterable[RssSource] | None = None,
    ) -> tuple[list[CatalystEvent], int, list[str]]:
        """Fetch all enabled sources concurrently.

        Returns ``(events, sources_ok, warnings)``. One failing feed never
        aborts the remaining feeds.
        """
        targets = self.enabled_sources(sources)
        if not targets:
            return [], 0, []

        timeout = httpx.Timeout(self.timeout)
        headers = {
            "User-Agent": self.settings.rss_user_agent,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
        }
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            headers=headers,
            transport=self.transport,
        ) as client:
            results = await asyncio.gather(
                *(self._fetch_source(client, source) for source in targets),
                return_exceptions=True,
            )

        events: list[CatalystEvent] = []
        warnings: list[str] = []
        sources_ok = 0
        for source, result in zip(targets, results, strict=True):
            if isinstance(result, BaseException):
                warnings.append(
                    f"RSS feed '{source.id}' failed: {result.__class__.__name__}."
                )
                continue
            source_events, warning = result
            if warning:
                warnings.append(warning)
                continue
            sources_ok += 1
            events.extend(source_events)
        return events, sources_ok, warnings


__all__ = [
    "RSS_TIMEOUT_SECONDS",
    "RssIngestor",
    "RssSource",
    "load_rss_sources",
    "resolve_data_file",
]

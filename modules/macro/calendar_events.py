"""Static macro & central-bank calendar with UTC countdown computation."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from core.config import Settings, get_settings
from modules.macro.rss_ingestor import resolve_data_file

VALID_REGIONS = frozenset({"INDIA", "US", "GLOBAL"})
VALID_IMPACTS = frozenset({"low", "medium", "high"})


def parse_utc(value: str | datetime) -> datetime:
    """Parse an ISO-8601 string or datetime into a timezone-aware UTC datetime."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class MacroCalendar:
    """Loads ``data/macro_calendar_2026_2027.json`` and serves upcoming events."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        path: str | Path | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        source_path = Path(path) if path is not None else resolve_data_file(
            self.settings, "macro_calendar_2026_2027.json"
        )
        self.source_path = source_path
        self.events = self._load(source_path)

    @staticmethod
    def _load(path: Path) -> list[dict[str, Any]]:
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = raw.get("events", raw) if isinstance(raw, dict) else raw
        events: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            item = {
                "event_id": str(entry.get("event_id", "")),
                "date_utc": entry.get("date_utc"),
                "region": str(entry.get("region", "GLOBAL")).upper(),
                "title": str(entry.get("title", "")),
                "category": str(entry.get("category", "macro")),
                "impact": str(entry.get("impact", "medium")).lower(),
                "previous": entry.get("previous"),
                "forecast": entry.get("forecast"),
                "actual": entry.get("actual"),
            }
            if not item["event_id"] or not item["date_utc"]:
                continue
            events.append(item)
        events.sort(key=lambda item: parse_utc(item["date_utc"]))
        return events

    def get_upcoming(
        self,
        *,
        now_utc: datetime | None = None,
        region: str | None = None,
        impact: str | None = None,
        days_ahead: int = 30,
    ) -> list[dict[str, Any]]:
        """Return upcoming events with countdown hours/days from ``now_utc``."""
        now = parse_utc(now_utc or datetime.now(UTC))
        horizon = now + timedelta(days=max(0, int(days_ahead)))
        region_filter = region.strip().upper() if region and region.strip() else None
        if region_filter == "ALL":
            region_filter = None
        impact_filter = impact.strip().lower() if impact and impact.strip() else None
        if impact_filter == "ALL":
            impact_filter = None

        upcoming: list[dict[str, Any]] = []
        for event in self.events:
            event_time = parse_utc(event["date_utc"])
            if event_time < now or event_time > horizon:
                continue
            if region_filter is not None and event["region"] != region_filter:
                continue
            if impact_filter is not None and event["impact"] != impact_filter:
                continue
            remaining_seconds = max(0.0, (event_time - now).total_seconds())
            enriched = dict(event)
            enriched["date_utc"] = iso_utc(event_time)
            enriched["countdown_hours"] = round(remaining_seconds / 3600.0, 2)
            enriched["countdown_days"] = round(remaining_seconds / 86400.0, 2)
            upcoming.append(enriched)
        upcoming.sort(key=lambda item: parse_utc(item["date_utc"]))
        return upcoming


def get_upcoming_events(
    *,
    now_utc: datetime | None = None,
    region: str | None = None,
    impact: str | None = None,
    days_ahead: int = 30,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Convenience wrapper creating a :class:`MacroCalendar` on demand."""
    return MacroCalendar(settings).get_upcoming(
        now_utc=now_utc,
        region=region,
        impact=impact,
        days_ahead=days_ahead,
    )


__all__ = [
    "VALID_IMPACTS",
    "VALID_REGIONS",
    "MacroCalendar",
    "get_upcoming_events",
    "iso_utc",
    "parse_utc",
]

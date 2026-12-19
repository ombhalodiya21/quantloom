"""Offline tests: deduplication, RSS, SEC EDGAR, FRED, calendar, routes."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app import create_app
from core.config import Settings
from core.contracts import CatalystEvent, OHLCVBar
from core.registry import InstrumentRegistry
from core.storage import MarketStore
from modules.macro.calendar_events import MacroCalendar
from modules.macro.deduplicator import (
    canonicalize_url,
    classify_impact,
    compute_event_id,
    normalize_headline,
    tag_entities,
)
from modules.macro.fred_macro import (
    FredClient,
    build_fred_csv_url,
    build_snapshot,
    parse_fred_csv,
    snapshot_to_catalyst_event,
)
from modules.macro.rss_ingestor import RssIngestor, RssSource
from modules.macro.sec_edgar import SecEdgarFetcher
from modules.macro.service import PULSE_DRIVER_IDS, MacroIntelligenceService


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path, **overrides)


def _seed_bars(store: MarketStore, canonical_id: str) -> None:
    start = datetime(2026, 12, 15, 0, 0, tzinfo=UTC)
    bars = []
    for offset, close in enumerate((100.0, 101.0, 103.5)):
        bars.append(
            OHLCVBar(
                canonical_id=canonical_id,
                timeframe="1d",
                timestamp=start + timedelta(days=offset),
                open=close - 0.5,
                high=close + 1.0,
                low=close - 1.0,
                close=close,
                volume=1000.0,
                source="test",
            )
        )
    store.upsert_bars(bars)


class _FakeRss:
    def __init__(self, events: list[CatalystEvent], warnings: list[str] | None = None) -> None:
        self.events = events
        self.warnings = warnings or []

    async def fetch(self) -> tuple[list[CatalystEvent], int, list[str]]:
        return self.events, 1, self.warnings


class _FakeSec:
    async def fetch(self) -> tuple[list[CatalystEvent], int, list[str]]:
        return [], 0, []


class _FakeFred:
    def __init__(self, snapshots: list[Any]) -> None:
        self.snapshots = snapshots

    async def fetch_all(self) -> tuple[list[Any], int, list[str]]:
        return self.snapshots, 1, []


# ---------------------------------------------------------------------------
# 1. Deduplicator + DuckDB single-row upsert
# ---------------------------------------------------------------------------


def test_deduplicator_canonicalizes_url_and_event_id(tmp_path: Path) -> None:
    url_a = "https://Example.com/news/story/?utm_source=twitter&utm_medium=social#top"
    url_b = "https://example.com/news/story?ref=newsletter&utm_campaign=daily"
    assert canonicalize_url(url_a) == "https://example.com/news/story"
    assert canonicalize_url(url_b) == "https://example.com/news/story"
    assert canonicalize_url("https://example.com/a?b=2&a=1#frag") == (
        "https://example.com/a?a=1&b=2"
    )
    assert normalize_headline("RBI Holds Repo Rate, Steady!") == "rbi holds repo rate steady"
    id_a = compute_event_id(url_a, "RBI holds repo rate steady")
    id_b = compute_event_id(url_b, "RBI holds repo rate steady")
    id_c = compute_event_id("https://example.com/other", "RBI holds repo rate steady")
    assert id_a == id_b
    assert id_a != id_c
    assert len(id_a) == 24
    assert all(char in "0123456789abcdef" for char in id_a)

    store = MarketStore(_settings(tmp_path))
    first = CatalystEvent(
        id=id_a,
        canonical_ids=["NFO:NIFTY", "FX:USDINR"],
        category="news",
        title="RBI holds repo rate steady",
        summary="Original copy",
        occurred_at=datetime(2026, 12, 17, 9, 0, tzinfo=UTC),
        source="Test Wire",
        source_url=url_a,
        payload={"impact": "high", "region": "INDIA"},
    )
    duplicate = first.model_copy(update={"source_url": url_b, "summary": "Syndicated copy"})
    store.upsert_catalyst(first)
    store.upsert_catalyst(duplicate)
    rows = store.query_catalysts(limit=10)
    assert len(rows) == 1
    assert rows[0]["id"] == id_a
    assert rows[0]["summary"] == "Syndicated copy"


# ---------------------------------------------------------------------------
# 2. Entity tagger + impact classification
# ---------------------------------------------------------------------------


def test_entity_tagger_matches_companies_and_macro_keywords() -> None:
    registry = InstrumentRegistry()
    tags = tag_entities(
        "RBI holds repo rate steady as Reliance posts Q3 results",
        registry,
    )
    assert "NFO:NIFTY" in tags
    assert "FX:USDINR" in tags
    assert "NSE:RELIANCE" in tags
    assert len(tags) == len(set(tags))

    assert set(tag_entities("FOMC minutes show Fed split", registry)) >= {
        "IDX:SPX",
        "IDX:DXY",
    }
    assert set(tag_entities("OPEC warns crude supply is tight", registry)) >= {
        "COMEX:BZ",
        "COMEX:CL",
    }
    assert "CRYPTO:BTCUSDT" in tag_entities("Bitcoin rallies past resistance", registry)
    assert classify_impact("RBI holds repo rate steady", "macro") == "high"
    assert classify_impact("Company announces dividend", "news") == "medium"
    assert classify_impact("Local sports roundup", "news") == "low"


# ---------------------------------------------------------------------------
# 3. FRED CSV parser, single-ID URL, and mocked free-mode fetch
# ---------------------------------------------------------------------------


def test_fred_csv_parser_and_single_id_url() -> None:
    csv_text = (
        "observation_date,DGS10\n"
        "2026-12-14,4.20\n"
        "2026-12-15,.\n"
        "2026-12-16,4.25\n"
        "2026-12-17,4.30\n"
    )
    observations = parse_fred_csv(csv_text)
    assert [item.value for item in observations] == [4.20, None, 4.25, 4.30]
    snapshot = build_snapshot("DGS10", observations)
    assert snapshot.latest == 4.30
    assert snapshot.previous == 4.25
    assert snapshot.delta == 0.05
    assert snapshot.observed_at == "2026-12-17"

    url = build_fred_csv_url("DGS10", "2026-01-01")
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert parts.scheme == "https"
    assert parts.netloc == "fred.stlouisfed.org"
    assert parts.path == "/graph/fredgraph.csv"
    assert query["id"] == ["DGS10"]
    assert len(query["id"]) == 1
    assert "," not in query["id"][0]
    assert query["cosd"] == ["2026-01-01"]
    assert query.get("id%5B%5D") is None


def test_fred_mock_transport_parses_csv_and_isolates_errors(tmp_path: Path) -> None:
    requested_urls: list[str] = []
    csv_body = "observation_date,DGS10\n2026-12-16,4.25\n2026-12-17,4.30\n"

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        query = parse_qs(request.url.query.decode())
        if query.get("id") == ["DGS2"]:
            raise httpx.ReadTimeout("FRED timeout", request=request)
        return httpx.Response(200, text=csv_body)

    transport = httpx.MockTransport(handler)
    settings = _settings(tmp_path)
    client = FredClient(
        settings=settings,
        transport=transport,
        series_ids=("DGS10", "DGS2"),
        start_date="2026-01-01",
        min_interval=0.0,
    )
    snapshots, sources_ok, warnings = asyncio.run(client.fetch_all())
    assert sources_ok == 1
    assert len(snapshots) == 1
    assert snapshots[0].latest == 4.30
    assert snapshots[0].previous == 4.25
    assert snapshots[0].delta == 0.05
    assert warnings and "DGS2" in warnings[0]
    assert len(requested_urls) == 2
    for raw_url in requested_urls:
        query = parse_qs(urlsplit(raw_url).query)
        assert len(query["id"]) == 1
        assert "," not in query["id"][0]


# ---------------------------------------------------------------------------
# 4. SEC EDGAR mocked submissions + User-Agent enforcement
# ---------------------------------------------------------------------------


def test_sec_edgar_parses_mocked_submissions_and_sends_user_agent(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    seen_headers: list[dict[str, str]] = []
    seen_urls: list[str] = []

    payload = {
        "cik": "1045810",
        "filings": {
            "recent": {
                "form": ["4", "8-K", "10-Q"],
                "accessionNumber": [
                    "0001045810-26-000010",
                    "0001045810-26-000020",
                    "0001045810-26-000030",
                ],
                "filingDate": ["2026-12-15", "2026-12-16", "2026-12-17"],
                "reportDate": ["2026-12-15", "2026-12-10", ""],
                "primaryDocument": ["xslF345X05/form4.xml", "nvda-8k.htm", "nvda-10q.htm"],
                "primaryDocDescription": ["Form 4", "Current Report", "Quarterly Report"],
                "acceptanceDateTime": [
                    "2026-12-15T20:00:00.000Z",
                    "2026-12-16T21:05:00.000Z",
                    "2026-12-17T20:10:00.000Z",
                ],
            }
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        seen_headers.append({key.lower(): value for key, value in request.headers.items()})
        return httpx.Response(200, json=payload)

    fetcher = SecEdgarFetcher(
        settings=settings,
        registry=InstrumentRegistry(),
        transport=httpx.MockTransport(handler),
    )
    events, sources_ok, warnings = asyncio.run(fetcher.fetch(tickers=["US:NVDA"]))
    assert warnings == []
    assert sources_ok == 1
    assert seen_urls == ["https://data.sec.gov/submissions/CIK0001045810.json"]
    assert seen_headers[0]["user-agent"] == settings.sec_user_agent
    assert len(events) == 3
    forms = {event.payload["form"] for event in events}
    assert forms == {"4", "8-K", "10-Q"}
    for event in events:
        assert event.category == "filing"
        assert event.canonical_ids == ["US:NVDA"]
        assert {"form", "accession", "filing_date"} <= set(event.payload)
        assert event.source == "SEC EDGAR"
    first = next(event for event in events if event.payload["form"] == "8-K")
    assert first.payload["accession"] == "0001045810-26-000020"
    assert first.payload["filing_date"] == "2026-12-16"


# ---------------------------------------------------------------------------
# 5. RSS ingestor: NSE XML parse + failing feed isolation
# ---------------------------------------------------------------------------


def test_rss_ingestor_parses_nse_feed_and_isolates_timeout(tmp_path: Path) -> None:
    nse_xml = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>NSE Announcements</title>
    <item>
      <title>Reliance Industries Limited - Announcement under Regulation 30</title>
      <link>https://nsearchives.nseindia.com/content/corp/RELIANCE_20261217.pdf?utm_source=rss</link>
      <pubDate>Thu, 17 Dec 2026 10:30:00 GMT</pubDate>
      <description>&lt;p&gt;Reliance Industries Limited board update.&lt;/p&gt;</description>
      <enclosure
        url="https://nsearchives.nseindia.com/content/corp/RELIANCE_20261217.pdf"
        type="application/pdf" length="1024" />
    </item>
  </channel>
</rss>"""

    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append({key.lower(): value for key, value in request.headers.items()})
        if "broken.invalid" in str(request.url):
            raise httpx.ReadTimeout("simulated timeout", request=request)
        return httpx.Response(200, text=nse_xml)

    sources = [
        RssSource(
            id="nse-announcements",
            name="NSE Official Announcements",
            url="https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml",
            category="filing",
            region="INDIA",
        ),
        RssSource(
            id="broken-feed",
            name="Broken Feed",
            url="https://broken.invalid/rss.xml",
            category="news",
            region="GLOBAL",
        ),
    ]
    ingestor = RssIngestor(
        registry=InstrumentRegistry(),
        settings=_settings(tmp_path),
        timeout=8.0,
        transport=httpx.MockTransport(handler),
    )
    events, sources_ok, warnings = asyncio.run(ingestor.fetch(sources=sources))
    assert sources_ok == 1
    assert len(events) == 1
    event = events[0]
    assert event.category == "filing"
    assert "NSE:RELIANCE" in event.canonical_ids
    assert event.payload["feed_id"] == "nse-announcements"
    assert event.payload["region"] == "INDIA"
    assert event.payload["attachment_url"] == (
        "https://nsearchives.nseindia.com/content/corp/RELIANCE_20261217.pdf"
    )
    assert event.payload["summary"] == "Reliance Industries Limited board update."
    assert len(warnings) == 1
    assert "broken-feed" in warnings[0]
    assert "timed out" in warnings[0].lower()
    assert seen_headers
    assert all(
        headers["user-agent"] == ingestor.settings.rss_user_agent for headers in seen_headers
    )
    assert ingestor.settings.rss_user_agent.startswith("Mozilla/5.0")


def test_rss_ingestor_parses_naive_nse_timestamp_in_source_timezone(tmp_path: Path) -> None:
    nse_xml = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>NSE Announcements</title>
    <item>
      <title>Reliance Industries Limited - Board Meeting Outcome</title>
      <link>https://nsearchives.nseindia.com/content/corp/RELIANCE_BOARD.xml</link>
      <pubDate>17-Dec-2026 17:03:19</pubDate>
      <description>Board meeting outcome.</description>
    </item>
  </channel>
</rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=nse_xml)

    sources = [
        RssSource(
            id="nse-announcements",
            name="NSE Official Announcements",
            url="https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml",
            category="filing",
            region="INDIA",
            timezone="Asia/Kolkata",
        )
    ]
    ingestor = RssIngestor(
        registry=InstrumentRegistry(),
        settings=_settings(tmp_path),
        timeout=8.0,
        transport=httpx.MockTransport(handler),
    )
    events, sources_ok, warnings = asyncio.run(ingestor.fetch(sources=sources))
    assert sources_ok == 1
    assert warnings == []
    assert len(events) == 1
    assert events[0].occurred_at == datetime(2026, 12, 17, 11, 33, 19, tzinfo=UTC)
    assert "NSE:RELIANCE" in events[0].canonical_ids


def test_calendar_loader_filters_and_countdown() -> None:
    calendar = MacroCalendar(_settings(Path("data")))
    now = datetime(2026, 12, 17, 0, 0, tzinfo=UTC)
    upcoming = calendar.get_upcoming(now_utc=now, days_ahead=30)
    assert upcoming
    assert all(item["countdown_hours"] >= 0 for item in upcoming)
    assert upcoming == sorted(upcoming, key=lambda item: item["date_utc"])
    india = calendar.get_upcoming(now_utc=now, region="INDIA", days_ahead=30)
    assert india
    assert all(item["region"] == "INDIA" for item in india)
    high = calendar.get_upcoming(now_utc=now, impact="high", days_ahead=30)
    assert high
    assert all(item["impact"] == "high" for item in high)
    titles = " ".join(item["title"].lower() for item in upcoming)
    assert "rbi" in titles or "cpi" in titles


# ---------------------------------------------------------------------------
# 6. FastAPI routes + public-mode refresh cooldown
# ---------------------------------------------------------------------------


def test_macro_routes_return_api_envelopes(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    application = create_app(settings)
    with TestClient(application) as client:
        store: MarketStore = application.state.market_store
        _seed_bars(store, "IDX:DXY")
        _seed_bars(store, "IDX:SPX")
        fred_observations = parse_fred_csv(
            "observation_date,DGS10\n2026-12-16,4.25\n2026-12-17,4.30\n"
        )
        store.upsert_catalyst(
            snapshot_to_catalyst_event(build_snapshot("DGS10", fred_observations))
        )
        store.upsert_catalyst(
            CatalystEvent(
                id="reliance-q3-2026",
                canonical_ids=["NSE:RELIANCE"],
                category="filing",
                title="Reliance Industries Limited Q3 results",
                summary="Quarterly results filed with NSE.",
                occurred_at=datetime(2026, 12, 17, 8, 30, tzinfo=UTC),
                source="NSE Official Announcements",
                source_url="https://www.nseindia.com/reliance-q3",
                payload={
                    "impact": "high",
                    "region": "INDIA",
                    "feed_id": "nse-financial-results",
                    "attachment_url": "https://www.nseindia.com/reliance-q3.pdf",
                    "category": "filing",
                },
            )
        )
        application.state.macro_service.clock = lambda: datetime(
            2026, 12, 17, 0, 0, tzinfo=UTC
        )

        pulse_response = client.get("/api/macro/pulse")
        assert pulse_response.status_code == 200
        pulse_body = pulse_response.json()
        assert set(pulse_body) == {"data", "provenance", "warnings"}
        pulse_ids = [item["canonical_id"] for item in pulse_body["data"]]
        assert len(pulse_ids) == 8
        assert pulse_ids == list(PULSE_DRIVER_IDS)
        for item in pulse_body["data"]:
            assert set(item["provenance"]) == {
                "source",
                "tier",
                "freshness",
                "fetched_at",
                "latency_ms",
            }
        dxy = next(item for item in pulse_body["data"] if item["canonical_id"] == "IDX:DXY")
        assert dxy["value"] == 103.5
        assert dxy["change_pct"] == pytest.approx(2.4752, abs=0.01)
        dgs10 = next(
            item for item in pulse_body["data"] if item["canonical_id"] == "FRED:DGS10"
        )
        assert dgs10["value"] == 4.30
        assert dgs10["delta"] == 0.05
        assert dgs10["tradable"] is False

        extended_body = client.get("/api/macro/pulse", params={"extended": "true"}).json()
        extended_ids = {item["canonical_id"] for item in extended_body["data"]}
        assert {"FRED:DGS2", "FRED:T10Y2Y", "FRED:FEDFUNDS"} <= extended_ids

        news_response = client.get(
            "/api/macro/news",
            params={"canonical_id": "NSE:RELIANCE"},
        )
        assert news_response.status_code == 200
        news_body = news_response.json()
        assert set(news_body) == {"data", "provenance", "warnings"}
        assert len(news_body["data"]) == 1
        item = news_body["data"][0]
        assert item["id"] == "reliance-q3-2026"
        assert item["canonical_ids"] == ["NSE:RELIANCE"]
        assert item["impact"] == "high"
        assert item["attachment_url"].endswith(".pdf")

        filtered = client.get(
            "/api/macro/news",
            params={"canonical_id": "NSE:RELIANCE", "impact": "low"},
        )
        assert filtered.status_code == 200
        assert filtered.json()["data"] == []

        calendar_response = client.get(
            "/api/macro/calendar",
            params={"days_ahead": 30, "region": "INDIA"},
        )
        assert calendar_response.status_code == 200
        calendar_body = calendar_response.json()
        assert set(calendar_body) == {"data", "provenance", "warnings"}
        assert calendar_body["data"]
        assert all(item["region"] == "INDIA" for item in calendar_body["data"])
        assert "countdown_hours" in calendar_body["data"][0]
        assert "countdown_days" in calendar_body["data"][0]

        assert client.get("/api/macro/news", params={"limit": 0}).status_code == 422
        assert (
            client.get("/api/macro/calendar", params={"region": "MARS"}).status_code
            == 422
        )

        # Seed refresh fakes so POST refresh stays 100% offline.
        refresh_event = CatalystEvent(
            id="refresh-news-1",
            canonical_ids=["NFO:NIFTY"],
            category="news",
            title="RBI policy preview",
            occurred_at=datetime(2026, 12, 17, 10, 0, tzinfo=UTC),
            source="Test Wire",
            source_url="https://example.com/rbi-preview",
            payload={"impact": "high", "region": "INDIA", "category": "news"},
        )
        snapshot = build_snapshot(
            "DGS2",
            parse_fred_csv("observation_date,DGS2\n2026-12-16,3.80\n2026-12-17,3.85\n"),
        )
        macro: MacroIntelligenceService = application.state.macro_service
        macro.rss_ingestor = _FakeRss([refresh_event], warnings=["feed skips"])
        macro.sec_fetcher = _FakeSec()
        macro.fred_client = _FakeFred([snapshot])

        refresh_response = client.post("/api/macro/refresh")
        assert refresh_response.status_code == 200
        refresh_body = refresh_response.json()
        assert set(refresh_body) == {"data", "provenance", "warnings"}
        assert refresh_body["data"]["ingested_count"] == 2
        assert refresh_body["data"]["sources_ok"] == 2
        assert "feed skips" in refresh_body["data"]["warnings"]
        assert "feed skips" in refresh_body["warnings"]
        # Local mode has no cooldown guard.
        assert client.post("/api/macro/refresh").status_code == 200


def test_macro_news_search_matches_older_items_beyond_recent_window(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = MarketStore(settings)
    base = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    for index in range(205):
        store.upsert_catalyst(
            CatalystEvent(
                id=f"filler-{index:03d}",
                canonical_ids=[],
                category="filing",
                title=f"NSE filler announcement {index}",
                occurred_at=base + timedelta(seconds=index),
                source="NSE Official Announcements",
                source_url=f"https://nsearchives.nseindia.in/filler-{index}",
                payload={"impact": "medium", "region": "INDIA"},
            )
        )
    store.upsert_catalyst(
        CatalystEvent(
            id="nvda-form-4-old",
            canonical_ids=["US:NVDA"],
            category="filing",
            title="NVDA Form 4: Statement of changes in beneficial ownership",
            occurred_at=base - timedelta(days=5),
            source="SEC EDGAR",
            source_url="https://www.sec.gov/Archives/edgar/data/1045810/nvda-form4.htm",
            payload={"impact": "medium", "region": "US"},
        )
    )
    service = MacroIntelligenceService(
        store,
        registry=InstrumentRegistry(),
        settings=settings,
    )
    results = service.get_news(q="NVDA", limit=10)
    assert [item["id"] for item in results] == ["nvda-form-4-old"]
    assert results[0]["canonical_ids"] == ["US:NVDA"]

    # Wildcard characters in the query are treated literally.
    assert service.get_news(q="%", limit=10) == []


def test_upsert_catalysts_batches_and_deduplicates_ids(tmp_path: Path) -> None:
    store = MarketStore(_settings(tmp_path))
    base = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    events = [
        CatalystEvent(
            id="dup",
            canonical_ids=["NSE:RELIANCE"],
            category="filing",
            title="First headline",
            occurred_at=base,
            source="NSE Official Announcements",
            source_url="https://example.com/dup-1",
            payload={"impact": "medium"},
        ),
        CatalystEvent(
            id="other",
            canonical_ids=["US:NVDA"],
            category="news",
            title="Other headline",
            occurred_at=base + timedelta(seconds=1),
            source="Yahoo Finance News",
            source_url="https://example.com/other",
            payload={"impact": "low"},
        ),
        CatalystEvent(
            id="dup",
            canonical_ids=["NSE:RELIANCE"],
            category="filing",
            title="Updated headline",
            occurred_at=base,
            source="NSE Official Announcements",
            source_url="https://example.com/dup-2",
            payload={"impact": "high"},
        ),
    ]
    assert store.upsert_catalysts(events) == ["dup", "other"]
    rows = {row["id"]: row for row in store.query_catalysts(limit=10)}
    assert set(rows) == {"dup", "other"}
    assert rows["dup"]["title"] == "Updated headline"
    assert rows["other"]["canonical_ids"] == ["US:NVDA"]
    assert store.upsert_catalysts([]) == []


def test_public_mode_refresh_enforces_cooldown(tmp_path: Path) -> None:
    settings = _settings(tmp_path, mode="public")
    application = create_app(settings)
    with TestClient(application) as client:
        macro: MacroIntelligenceService = application.state.macro_service
        macro.rss_ingestor = _FakeRss([])
        macro.sec_fetcher = _FakeSec()
        macro.fred_client = _FakeFred([])

        first = client.post("/api/macro/refresh")
        assert first.status_code == 200
        assert set(first.json()) == {"data", "provenance", "warnings"}

        second = client.post("/api/macro/refresh")
        assert second.status_code == 429
        body = second.json()
        assert set(body) == {"error"}
        assert body["error"]["code"] == "MACRO_REFRESH_COOLDOWN"
        assert body["error"]["retryable"] is True

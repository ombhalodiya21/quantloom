"""Tests: registry, providers, feed router, REST routes, EOD script.

All network calls (yfinance, ccxt, Binance WebSocket) are mocked; tests run
fully offline.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from yfinance.exceptions import YFRateLimitError

import core.providers.binance_provider as binance_provider_module
import core.providers.yfinance_provider as yfinance_provider_module
from app import create_app
from core.calendar import MarketCalendar
from core.config import Settings
from core.contracts import AssetClass, OHLCVBar
from core.feed_router import FeedRouter
from core.providers.base import (
    BaseFeedProvider,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from core.providers.binance_provider import BinancePublicProvider
from core.providers.yfinance_provider import YFinanceProvider
from core.registry import InstrumentRegistry
from core.storage import MarketStore


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data", **overrides)


def _bar(
    canonical_id: str = "NSE:RELIANCE",
    timeframe: str = "1d",
    timestamp: datetime | None = None,
    *,
    close: float = 100.0,
    source: str = "test",
) -> OHLCVBar:
    return OHLCVBar(
        canonical_id=canonical_id,
        timeframe=timeframe,
        timestamp=timestamp or datetime.now(UTC),
        open=close - 1.0,
        high=close + 1.0,
        low=close - 2.0,
        close=close,
        volume=1000.0,
        source=source,
    )


class AlwaysOpenCalendar(MarketCalendar):
    """Calendar stub for feed tests that exercise cache/provider behavior only."""

    def is_market_open(self, market: Any, at: Any) -> bool:
        return True


class FakeProvider(BaseFeedProvider):
    name = "fake"
    tier = "free"
    freshness = "delayed"

    def __init__(
        self,
        bars: list[OHLCVBar] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.bars = bars or []
        self.error = error
        self.calls = 0

    async def fetch_ohlcv(
        self, instrument: Any, timeframe: str, limit: int = 300
    ) -> list[OHLCVBar]:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return list(self.bars)

    async def fetch_quote(self, instrument: Any) -> dict[str, Any]:
        return {}


# ---------------------------------------------------------------------------
# 1. Canonical instrument registry
# ---------------------------------------------------------------------------


def test_instrument_registry_covers_all_asset_classes_and_search() -> None:
    registry = InstrumentRegistry()

    instruments = registry.list_by_asset_class()
    covered = {instrument.asset_class for instrument in instruments}
    assert covered == set(AssetClass)

    expected_ids = {
        "NSE:RELIANCE",
        "NSE:ONGC",
        "NSE:IOC",
        "NSE:TCS",
        "NSE:INFY",
        "NSE:WIPRO",
        "NSE:HDFCBANK",
        "NSE:ICICIBANK",
        "NSE:SBIN",
        "NFO:NIFTY",
        "NFO:BANKNIFTY",
        "NFO:SENSEX",
        "IDX:SPX",
        "IDX:NDX",
        "IDX:DJI",
        "IDX:DAX",
        "IDX:N225",
        "IDX:HSI",
        "IDX:VIX",
        "IDX:INDIAVIX",
        "IDX:DXY",
        "COMEX:GC",
        "COMEX:SI",
        "COMEX:CL",
        "COMEX:BZ",
        "COMEX:NG",
        "MCX:GOLD",
        "FX:USDINR",
        "FX:EURUSD",
        "FX:GBPUSD",
        "FX:USDJPY",
        "US:NVDA",
        "US:AMD",
        "US:AVGO",
        "US:AAPL",
        "US:MSFT",
        "US:GOOGL",
        "US:SPY",
        "US:QQQ",
        "US:DIA",
        "CRYPTO:BTCUSDT",
        "CRYPTO:ETHUSDT",
        "CRYPTO:SOLUSDT",
    }
    assert {item.canonical_id for item in instruments} == expected_ids

    # Exact provider symbol mappings.
    assert registry.provider_map["NSE:RELIANCE"]["yfinance"] == "RELIANCE.NS"
    assert registry.provider_map["NSE:RELIANCE"]["kotak"] == "RELIANCE"
    assert registry.provider_map["NFO:NIFTY"]["yfinance"] == "^NSEI"
    assert registry.provider_map["NFO:BANKNIFTY"]["yfinance"] == "^NSEBANK"
    assert registry.provider_map["NFO:SENSEX"]["yfinance"] == "^BSESN"
    assert registry.provider_map["IDX:SPX"]["yfinance"] == "^GSPC"
    assert registry.provider_map["IDX:DXY"]["yfinance"] == "DX-Y.NYB"
    assert registry.provider_map["COMEX:GC"]["yfinance"] == "GC=F"
    assert registry.provider_map["MCX:GOLD"]["yfinance"] == "GC=F"
    assert registry.provider_map["FX:USDINR"]["yfinance"] == "USDINR=X"
    assert registry.provider_map["US:NVDA"]["yfinance"] == "NVDA"
    assert registry.provider_map["CRYPTO:BTCUSDT"]["binance"] == "BTC/USDT"
    assert registry.provider_symbol("CRYPTO:BTCUSDT", "binance") == "BTC/USDT"

    assert registry.get("NSE:RELIANCE") is not None
    assert registry.get("NSE:RELIANCE").symbol == "RELIANCE"  # type: ignore[union-attr]
    assert registry.get("NSE:DOES_NOT_EXIST") is None

    crypto = registry.list_by_asset_class(AssetClass.CRYPTO)
    assert [item.canonical_id for item in crypto] == [
        "CRYPTO:BTCUSDT",
        "CRYPTO:ETHUSDT",
        "CRYPTO:SOLUSDT",
    ]
    assert len(registry.list_by_asset_class(AssetClass.INDIA_EQUITY)) == 9
    assert len(registry.list_by_asset_class(AssetClass.US_EQUITY)) == 9
    assert len(registry.list_by_asset_class(AssetClass.INDIA_FNO)) == 3

    # Every equity carries a sector tag and at least a couple of peers.
    for instrument in (
        registry.list_by_asset_class(AssetClass.INDIA_EQUITY)
        + registry.list_by_asset_class(AssetClass.US_EQUITY)
    ):
        assert instrument.sector
        assert len(instrument.peers) >= 2
        assert instrument.canonical_id not in instrument.peers
        for peer_id in instrument.peers:
            peer = registry.get(peer_id)
            assert peer is not None
            assert peer.sector == instrument.sector
            assert instrument.canonical_id in peer.peers
    assert "India IT" in {item.sector for item in registry.list_by_sector("India IT")}
    assert registry.get_sector("NSE:TCS") == "India IT"
    assert {item.canonical_id for item in registry.get_peers("NSE:TCS")} == {
        "NSE:INFY",
        "NSE:WIPRO",
    }

    # Case-insensitive search across canonical_id, symbol, and venue/exchange.
    assert [item.canonical_id for item in registry.search("reLiAnCe")] == [
        "NSE:RELIANCE"
    ]
    assert {item.canonical_id for item in registry.search("btc")} == {"CRYPTO:BTCUSDT"}
    assert {item.canonical_id for item in registry.search("comex")} == {
        "COMEX:GC",
        "COMEX:SI",
        "COMEX:CL",
        "COMEX:BZ",
        "COMEX:NG",
    }
    assert len(registry.search("nse", limit=2)) == 2
    assert registry.search("no-such-symbol") == []
    assert registry.search("reliance", limit=0) == []


# ---------------------------------------------------------------------------
# 2. Cache-first feed router
# ---------------------------------------------------------------------------


def test_feed_router_fetches_then_serves_from_duckdb_cache(tmp_path: Path) -> None:
    store = MarketStore(_settings(tmp_path))
    registry = InstrumentRegistry()
    # Daily bars naturally have an older bar timestamp (e.g. session midnight);
    # freshness must be based on when DuckDB ingested the cache entry.
    fresh_bar = _bar(timestamp=datetime.now(UTC) - timedelta(hours=8))
    provider = FakeProvider(bars=[fresh_bar])
    router = FeedRouter(
        store=store,
        registry=registry,
        free_providers={AssetClass.INDIA_EQUITY: provider},
        calendar=AlwaysOpenCalendar(),
    )

    bars, provenance, warnings = asyncio.run(
        router.get_bars("NSE:RELIANCE", "1d", limit=300)
    )
    assert provider.calls == 1
    assert len(bars) == 1
    assert bars[0]["canonical_id"] == "NSE:RELIANCE"
    assert bars[0]["close"] == 100.0
    assert provenance.source == "fake"
    assert provenance.tier == "free"
    assert provenance.freshness == "delayed"
    assert warnings == []
    assert len(store.get_bars("NSE:RELIANCE", "1d")) == 1

    cached_bars, cached_provenance, cached_warnings = asyncio.run(
        router.get_bars("NSE:RELIANCE", "1d", limit=300)
    )
    assert provider.calls == 1
    assert cached_bars == bars
    assert cached_provenance.source == "duckdb-cache"
    assert cached_provenance.tier == "cache"
    assert cached_provenance.freshness == "cached"
    assert cached_warnings == []

    # Unknown instrument raises KeyError for the API layer to map to 404.
    with pytest.raises(KeyError):
        asyncio.run(router.get_bars("NSE:UNKNOWN", "1d"))


# ---------------------------------------------------------------------------
# 3. Graceful degradation to stale DuckDB cache
# ---------------------------------------------------------------------------


def test_feed_router_serves_stale_cache_on_rate_limit(tmp_path: Path) -> None:
    store = MarketStore(_settings(tmp_path))
    registry = InstrumentRegistry()
    stale_bar = _bar(
        timestamp=datetime.now(UTC) - timedelta(hours=2),
        close=99.5,
        source="yfinance",
    )
    store.upsert_bars([stale_bar])
    with duckdb.connect(str(store.db_path)) as con:
        con.execute(
            "UPDATE ohlcv_bars SET ingested_at = ? "
            "WHERE canonical_id = ? AND timeframe = ?",
            [datetime.now(UTC) - timedelta(hours=2), "NSE:RELIANCE", "1d"],
        )

    provider = FakeProvider(error=ProviderRateLimitError("429 Too Many Requests"))
    router = FeedRouter(
        store=store,
        registry=registry,
        free_providers={AssetClass.INDIA_EQUITY: provider},
        calendar=AlwaysOpenCalendar(),
    )

    bars, provenance, warnings = asyncio.run(
        router.get_bars("NSE:RELIANCE", "1d", max_cache_age_sec=300)
    )
    assert provider.calls == 1
    assert len(bars) == 1
    assert bars[0]["close"] == 99.5
    assert provenance.source == "duckdb-cache"
    assert provenance.tier == "cache"
    assert provenance.freshness == "stale"
    assert warnings
    assert any("stale" in warning.lower() for warning in warnings)

    # Without cached data the rate-limit error propagates for an honest 429.
    with pytest.raises(ProviderRateLimitError):
        asyncio.run(router.get_bars("NSE:TCS", "1d"))


# ---------------------------------------------------------------------------
# 4. YFinanceProvider: empty frames, no custom session, retries, mapping
# ---------------------------------------------------------------------------


def test_yfinance_provider_rejects_empty_frame_and_never_passes_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticker_instances: list[Any] = []

    class EmptyTicker:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.args = args
            self.kwargs = kwargs
            self.history_args: tuple[Any, ...] = ()
            self.history_kwargs: dict[str, Any] = {}
            ticker_instances.append(self)

        def history(self, *args: Any, **kwargs: Any) -> pd.DataFrame:
            self.history_args = args
            self.history_kwargs = kwargs
            return pd.DataFrame()

    monkeypatch.setattr(yfinance_provider_module.yf, "Ticker", EmptyTicker)
    registry = InstrumentRegistry()
    instrument = registry.get("NSE:RELIANCE")
    assert instrument is not None
    provider = YFinanceProvider(backoff_base_sec=0.0)

    bars = asyncio.run(provider.fetch_ohlcv(instrument, "1d", limit=10))
    assert bars == []
    assert len(ticker_instances) == 1
    ticker = ticker_instances[0]
    assert ticker.args == ("RELIANCE.NS",)
    assert "session" not in ticker.kwargs
    assert ticker.history_args == ()
    assert "session" not in ticker.history_kwargs
    assert ticker.history_kwargs["period"] == "2y"
    assert ticker.history_kwargs["interval"] == "1d"

    # Timestamps normalize to UTC and bars are valid OHLCVBar models.
    index = pd.DatetimeIndex(
        [
            pd.Timestamp("2026-12-16 15:30", tz="America/New_York"),
            pd.Timestamp("2026-12-17 15:30", tz="America/New_York"),
        ]
    )
    frame = pd.DataFrame(
        {
            "Open": [100.0, 102.0],
            "High": [105.0, 108.0],
            "Low": [99.0, 101.0],
            "Close": [104.0, 107.0],
            "Volume": [1000.0, 1500.0],
        },
        index=index,
    )

    class PopulatedTicker(EmptyTicker):
        def history(self, *args: Any, **kwargs: Any) -> pd.DataFrame:
            self.history_args = args
            self.history_kwargs = kwargs
            return frame

    monkeypatch.setattr(yfinance_provider_module.yf, "Ticker", PopulatedTicker)
    normalized = asyncio.run(provider.fetch_ohlcv(instrument, "1d", limit=1))
    assert len(normalized) == 1
    assert normalized[0].timestamp.tzinfo is UTC
    assert normalized[0].close == 107.0
    assert normalized[0].source == "yfinance"
    assert normalized[0].high >= normalized[0].low


def test_yfinance_provider_rate_limit_and_retry_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = InstrumentRegistry()
    instrument = registry.get("US:NVDA")
    assert instrument is not None
    provider = YFinanceProvider(max_retries=2, backoff_base_sec=0.0)

    class RateLimitedTicker:
        calls = 0

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def history(self, *args: Any, **kwargs: Any) -> pd.DataFrame:
            RateLimitedTicker.calls += 1
            raise YFRateLimitError()

    monkeypatch.setattr(yfinance_provider_module.yf, "Ticker", RateLimitedTicker)
    with pytest.raises(ProviderRateLimitError):
        asyncio.run(provider.fetch_ohlcv(instrument, "1d"))
    assert RateLimitedTicker.calls == 1

    class FlakyTicker:
        calls = 0

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def history(self, *args: Any, **kwargs: Any) -> pd.DataFrame:
            FlakyTicker.calls += 1
            raise RuntimeError("temporary upstream disconnect")

    monkeypatch.setattr(yfinance_provider_module.yf, "Ticker", FlakyTicker)
    with pytest.raises(ProviderUnavailableError):
        asyncio.run(provider.fetch_ohlcv(instrument, "1d"))
    # Initial attempt plus max 2 retries.
    assert FlakyTicker.calls == 3


# ---------------------------------------------------------------------------
# 5. Feed-mode REST routes (local toggle + public 403)
# ---------------------------------------------------------------------------


def test_feed_mode_toggles_in_local_mode(tmp_path: Path) -> None:
    application = create_app(_settings(tmp_path, mode="local"))
    with TestClient(application) as client:
        response = client.get("/api/system/feed-mode")
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"data", "provenance", "warnings"}
        assert body["data"]["mode"] == "free"

        switched = client.post("/api/system/feed-mode", json={"mode": "byo_api"})
        assert switched.status_code == 200
        assert switched.json()["data"]["mode"] == "byo_api"
        assert application.state.feed_router.mode == "byo_api"

        assert client.get("/api/system/feed-mode").json()["data"]["mode"] == "byo_api"

        back = client.post("/api/system/feed-mode", json={"mode": "free"})
        assert back.status_code == 200
        assert back.json()["data"]["mode"] == "free"

        invalid = client.post("/api/system/feed-mode", json={"mode": "paid"})
        assert invalid.status_code == 422
        assert set(invalid.json()) == {"error"}


def test_feed_mode_byo_api_returns_403_in_public_mode(tmp_path: Path) -> None:
    application = create_app(_settings(tmp_path, mode="public"))
    with TestClient(application) as client:
        response = client.post("/api/system/feed-mode", json={"mode": "byo_api"})
        assert response.status_code == 403
        body = response.json()
        assert set(body) == {"error"}
        assert set(body["error"]) == {"code", "message", "retryable"}
        assert body["error"]["retryable"] is False
        assert "data" not in body
        assert "provenance" not in body
        assert application.state.feed_router.mode == "free"

        free_response = client.post("/api/system/feed-mode", json={"mode": "free"})
        assert free_response.status_code == 200
        assert free_response.json()["data"]["mode"] == "free"


# ---------------------------------------------------------------------------
# Market REST endpoints
# ---------------------------------------------------------------------------


def test_market_instruments_and_bars_endpoints(tmp_path: Path) -> None:
    application = create_app(_settings(tmp_path))
    with TestClient(application) as client:
        instruments_response = client.get(
            "/api/market/instruments", params={"asset_class": "crypto"}
        )
        assert instruments_response.status_code == 200
        body = instruments_response.json()
        assert set(body) == {"data", "provenance", "warnings"}
        assert [item["canonical_id"] for item in body["data"]] == [
            "CRYPTO:BTCUSDT",
            "CRYPTO:ETHUSDT",
            "CRYPTO:SOLUSDT",
        ]

        search_response = client.get(
            "/api/market/instruments", params={"q": "reliance"}
        )
        assert [item["canonical_id"] for item in search_response.json()["data"]] == [
            "NSE:RELIANCE"
        ]

        bad_filter = client.get(
            "/api/market/instruments", params={"asset_class": "unknown"}
        )
        assert bad_filter.status_code == 422
        assert set(bad_filter.json()) == {"error"}

        provider = FakeProvider(
            bars=[_bar(timestamp=datetime.now(UTC) - timedelta(seconds=5))]
        )
        application.state.feed_router.calendar = AlwaysOpenCalendar()
        application.state.feed_router.free_providers[AssetClass.INDIA_EQUITY] = provider

        bars_response = client.get(
            "/api/market/bars",
            params={
                "canonical_id": "NSE:RELIANCE",
                "timeframe": "1d",
                "limit": 300,
            },
        )
        assert bars_response.status_code == 200
        bars_body = bars_response.json()
        assert set(bars_body) == {"data", "provenance", "warnings"}
        assert len(bars_body["data"]) == 1
        assert bars_body["data"][0]["canonical_id"] == "NSE:RELIANCE"
        assert bars_body["provenance"]["source"] == "fake"
        assert bars_body["warnings"] == []

        cached_response = client.get(
            "/api/market/bars",
            params={"canonical_id": "NSE:RELIANCE", "timeframe": "1d"},
        )
        assert cached_response.status_code == 200
        assert cached_response.json()["provenance"]["source"] == "duckdb-cache"
        assert provider.calls == 1

        unknown = client.get(
            "/api/market/bars",
            params={"canonical_id": "NSE:NOT_A_SYMBOL", "timeframe": "1d"},
        )
        assert unknown.status_code == 404
        assert unknown.json()["error"]["code"] == "INSTRUMENT_NOT_FOUND"
        assert unknown.json()["error"]["retryable"] is False


# ---------------------------------------------------------------------------
# Binance provider + public WebSocket stream (mocked)
# ---------------------------------------------------------------------------


def test_binance_provider_uses_public_ccxt_and_normalizes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exchange_calls: list[dict[str, Any]] = []

    class FakeExchange:
        def __init__(self) -> None:
            self.ohlcv_calls: list[tuple[str, str, int]] = []
            self.ticker_calls: list[str] = []

        def fetch_ohlcv(
            self, symbol: str, timeframe: str = "1m", limit: int | None = None
        ) -> list[list[float]]:
            self.ohlcv_calls.append((symbol, timeframe, int(limit or 0)))
            return [[1734415200000, 100.0, 110.0, 95.0, 105.0, 1234.5]]

        def fetch_ticker(self, symbol: str) -> dict[str, Any]:
            self.ticker_calls.append(symbol)
            return {
                "last": 105.0,
                "percentage": 5.0,
                "timestamp": 1734415260000,
                "baseVolume": 1234.5,
                "high": 110.0,
                "low": 95.0,
            }

    exchange = FakeExchange()

    def fake_binance(options: dict[str, Any]) -> FakeExchange:
        exchange_calls.append(dict(options))
        return exchange

    monkeypatch.setattr(binance_provider_module.ccxt, "binance", fake_binance)
    provider = BinancePublicProvider(backoff_base_sec=0.0)
    instrument = InstrumentRegistry().get("CRYPTO:BTCUSDT")
    assert instrument is not None

    bars = asyncio.run(provider.fetch_ohlcv(instrument, "1h", limit=10))
    assert exchange_calls == [{"enableRateLimit": True}]
    assert "apiKey" not in exchange_calls[0]
    assert exchange.ohlcv_calls == [("BTC/USDT", "1h", 10)]
    assert len(bars) == 1
    assert bars[0].canonical_id == "CRYPTO:BTCUSDT"
    assert bars[0].close == 105.0
    assert bars[0].source == "binance"
    assert bars[0].timestamp.tzinfo is UTC

    quote = asyncio.run(provider.fetch_quote(instrument))
    assert exchange.ticker_calls == ["BTC/USDT"]
    assert quote["price"] == 105.0
    assert quote["change_pct"] == 5.0
    assert quote["source"] == "binance"


def test_binance_stream_broadcasts_normalized_tick(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    urls: list[str] = []
    message = json.dumps(
        {
            "e": "kline",
            "E": 1734415260000,
            "s": "BTCUSDT",
            "k": {
                "t": 1734415200000,
                "T": 1734415259999,
                "s": "BTCUSDT",
                "i": "1m",
                "o": "100.0",
                "h": "110.0",
                "l": "95.0",
                "c": "105.0",
                "v": "12.5",
                "x": True,
            },
        }
    )

    class FakeWebSocket:
        async def __aenter__(self) -> FakeWebSocket:
            return self

        async def __aexit__(self, *args: Any) -> bool:
            return False

        async def recv(self) -> str:
            return message

    class FakeHub:
        def __init__(self, stop: asyncio.Event) -> None:
            self.stop = stop
            self.received: list[tuple[str, dict[str, Any]]] = []

        async def broadcast(self, channel: str, payload: dict[str, Any]) -> int:
            self.received.append((channel, payload))
            self.stop.set()
            return 1

    def fake_connect(url: str, *args: Any, **kwargs: Any) -> FakeWebSocket:
        urls.append(url)
        return FakeWebSocket()

    monkeypatch.setattr(binance_provider_module.websockets, "connect", fake_connect)

    async def run_stream() -> FakeHub:
        stop_event = asyncio.Event()
        hub = FakeHub(stop_event)
        await asyncio.wait_for(
            binance_provider_module.stream_kline_to_hub(
                "CRYPTO:BTCUSDT", hub, stop_event  # type: ignore[arg-type]
            ),
            timeout=1.0,
        )
        return hub

    hub = asyncio.run(run_stream())
    assert urls == ["wss://stream.binance.com:9443/ws/btcusdt@kline_1m"]
    assert len(hub.received) == 1
    channel, payload = hub.received[0]
    assert channel == "CRYPTO:BTCUSDT"
    assert payload["price"] == 105.0
    assert payload["change_pct"] == 5.0
    assert payload["timestamp"] == 1734415200
    assert payload["source"] == "binance"
    assert set(payload) >= {"price", "change_pct", "timestamp", "source"}


# ---------------------------------------------------------------------------
# 6. EOD ingestion script (dry-run + real write, fully mocked)
# ---------------------------------------------------------------------------


def _load_ingest_script() -> Any:
    script_path = Path(__file__).resolve().parents[1] / "scripts" / "ingest_eod.py"
    spec = importlib.util.spec_from_file_location("quantloom_ingest_eod", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_ingest_eod_dry_run_exits_zero_with_mocked_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load_ingest_script()
    calls: list[tuple[str, str, str]] = []

    async def fake_fetch(
        self: Any, instrument: Any, timeframe: str, limit: int = 300
    ) -> list[OHLCVBar]:
        calls.append((self.name, instrument.canonical_id, timeframe))
        return [
            _bar(
                instrument.canonical_id,
                timeframe,
                datetime.now(UTC) - timedelta(seconds=1),
                close=250.0,
                source=self.name,
            )
        ]

    monkeypatch.setattr(YFinanceProvider, "fetch_ohlcv", fake_fetch)
    monkeypatch.setattr(BinancePublicProvider, "fetch_ohlcv", fake_fetch)

    lake_dir = tmp_path / "lake"
    exit_code = module.main(["--dry-run", "--data-dir", str(lake_dir)])
    assert exit_code == 0
    assert len(calls) == len(InstrumentRegistry().list_all())
    assert all(timeframe == "1d" for _, _, timeframe in calls)
    assert {name for name, _, _ in calls} == {"yfinance", "binance"}
    assert list((lake_dir / "parquet").rglob("*.parquet")) == []


def test_ingest_eod_writes_partitioned_parquet_without_r2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load_ingest_script()

    async def fake_fetch(
        self: Any, instrument: Any, timeframe: str, limit: int = 300
    ) -> list[OHLCVBar]:
        return [
            _bar(
                instrument.canonical_id,
                timeframe,
                datetime.now(UTC) - timedelta(seconds=1),
                close=250.0,
                source=self.name,
            )
        ]

    monkeypatch.setattr(YFinanceProvider, "fetch_ohlcv", fake_fetch)
    monkeypatch.setattr(BinancePublicProvider, "fetch_ohlcv", fake_fetch)
    for key in (
        "R2_ACCOUNT_ID",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
        "R2_BUCKET",
        "QUANTLOOM_R2_ACCOUNT_ID",
        "QUANTLOOM_R2_ACCESS_KEY_ID",
        "QUANTLOOM_R2_SECRET_ACCESS_KEY",
        "QUANTLOOM_R2_BUCKET",
    ):
        monkeypatch.delenv(key, raising=False)

    lake_dir = tmp_path / "lake"
    exit_code = module.main(["--data-dir", str(lake_dir)])
    assert exit_code == 0
    files = list((lake_dir / "parquet" / "ohlcv_1d").rglob("*.parquet"))
    assert len(files) == 1
    frame = pd.read_parquet(files[0])
    assert len(frame) == len(InstrumentRegistry().list_all())
    assert set(frame["canonical_id"]) == {
        item.canonical_id for item in InstrumentRegistry().list_all()
    }

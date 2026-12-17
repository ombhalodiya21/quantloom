"""Phase 2 tests: dual-mode DuckDB/SQLite storage, contracts, and WebSocket hub."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import create_app
from core.config import Settings
from core.contracts import (
    ApiErrorResponse,
    ApiResponse,
    AssetClass,
    CatalystEvent,
    ChartDrawing,
    FundamentalSnapshot,
    Instrument,
    JournalEntry,
    OHLCVBar,
    OptionContractSnapshot,
    PaperOrder,
    Provenance,
    WatchlistItem,
    WsClientMessage,
    WsServerMessage,
)
from core.storage import MarketStore
from core.user_db import UserStateStore


def _make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data", **overrides)


def _wait_until(predicate: Any, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


# ---------------------------------------------------------------------------
# Contracts
# ---------------------------------------------------------------------------


def test_contract_models_and_envelopes() -> None:
    assert {asset.value for asset in AssetClass} == {
        "india_equity",
        "india_fno",
        "global_index",
        "commodity",
        "forex",
        "us_equity",
        "crypto",
    }

    provenance = Provenance(
        source="nse",
        tier="free",
        freshness="live",
        fetched_at=datetime(2026, 12, 17, 12, 0, tzinfo=UTC),
        latency_ms=12.4,
    )
    envelope = ApiResponse[dict[str, Any]](
        data={"ok": True}, provenance=provenance, warnings=[]
    )
    dumped = envelope.model_dump(mode="json")
    assert set(dumped) == {"data", "provenance", "warnings"}
    assert dumped["provenance"]["fetched_at"] == "2026-12-17T12:00:00Z"

    error = ApiErrorResponse(
        error={"code": "MARKET_DATA_UNAVAILABLE", "message": "Unavailable", "retryable": True}
    )
    assert set(error.model_dump()) == {"error"}

    instrument = Instrument(
        canonical_id="NSE:RELIANCE",
        symbol="RELIANCE",
        venue="NSE",
        asset_class=AssetClass.INDIA_EQUITY,
        name="Reliance Industries Limited",
    )
    assert instrument.asset_class is AssetClass.INDIA_EQUITY

    bar = OHLCVBar(
        canonical_id="NSE:RELIANCE",
        timeframe="1d",
        timestamp=datetime(2026, 12, 17, 9, 15, tzinfo=UTC),
        open=100.0,
        high=105.0,
        low=99.0,
        close=104.0,
        volume=1000.0,
    )
    assert bar.timestamp.tzinfo is UTC

    # Additional domain contracts instantiate cleanly.
    assert OptionContractSnapshot(
        canonical_id="NSE:NIFTY",
        underlying="NIFTY",
        expiry="2026-12-24",
        strike=25000.0,
        option_type="CE",
    ).strike == 25000.0
    snapshot = FundamentalSnapshot(canonical_id="NSE:RELIANCE", metrics={"pe": 24.5})
    assert snapshot.metrics["pe"] == 24.5
    assert ChartDrawing(id="d1", canonical_id="NSE:RELIANCE", kind="trendline").id == "d1"
    assert (
        PaperOrder(id="p1", canonical_id="NSE:RELIANCE", side="buy", quantity=1).status
        == "pending"
    )
    assert JournalEntry(id="j1", title="Note").title == "Note"

    with pytest.raises(ValueError):
        ApiResponse[dict[str, Any]](
            data={}, provenance=provenance, warnings=[], extra_field="nope"  # type: ignore[call-arg]
        )
    with pytest.raises(ValueError):
        WsClientMessage(op="subscribe", channels=[])
    with pytest.raises(ValueError):
        WsClientMessage(op="ping", channels=["NSE:RELIANCE"])
    with pytest.raises(ValueError):
        WsClientMessage(op="bad", channels=[])

    frame = WsServerMessage(op="pong", channel="", payload={})
    assert set(json.loads(frame.to_frame())) == {"op", "channel", "payload", "ts"}


# ---------------------------------------------------------------------------
# DuckDB MarketStore: concurrency
# ---------------------------------------------------------------------------


def test_market_store_concurrent_bar_writes_and_reads(tmp_path: Path) -> None:
    store = MarketStore(_make_settings(tmp_path))
    n_threads = 10
    bars_per_thread = 20
    batch_size = 5
    base = datetime(2026, 12, 17, 9, 15, tzinfo=UTC)
    barrier = threading.Barrier(n_threads)
    errors: list[BaseException] = []
    read_counts: dict[int, int] = {}
    results_lock = threading.Lock()

    def worker(idx: int) -> None:
        try:
            barrier.wait(timeout=10)
            for batch in range(bars_per_thread // batch_size):
                batch_bars = []
                for offset in range(batch_size):
                    i = batch * batch_size + offset
                    ts = base + timedelta(minutes=idx * bars_per_thread + i)
                    batch_bars.append(
                        OHLCVBar(
                            canonical_id="NSE:CONCURRENT",
                            timeframe="1m",
                            timestamp=ts,
                            open=100.0 + i,
                            high=102.0 + i,
                            low=99.0 + i,
                            close=101.0 + i,
                            volume=1000.0 + i,
                        )
                    )
                store.upsert_bars(batch_bars)
                rows = store.get_bars("NSE:CONCURRENT", "1m")
                with results_lock:
                    read_counts[idx] = len(rows)
        except BaseException as exc:  # noqa: BLE001 - captured for assertion
            with results_lock:
                errors.append(exc)

    threads = [threading.Thread(target=worker, args=(idx,)) for idx in range(n_threads)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
        assert not thread.is_alive()

    assert errors == []
    expected = n_threads * bars_per_thread
    final = store.get_bars("NSE:CONCURRENT", "1m")
    assert len(final) == expected
    assert len({bar.timestamp for bar in final}) == expected
    assert sorted(read_counts) == list(range(n_threads))
    assert all(count >= batch_size for count in read_counts.values())

    # Upsert is idempotent on the composite primary key.
    updated = final[0].model_copy(update={"close": 102.0})
    store.upsert_bars([updated])
    after = store.get_bars("NSE:CONCURRENT", "1m", limit=expected)
    assert len(after) == expected
    assert after[0].close == 102.0

    window = store.get_bars(
        "NSE:CONCURRENT",
        "1m",
        start=base,
        end=base + timedelta(minutes=4),
    )
    assert len(window) == 5


# ---------------------------------------------------------------------------
# DuckDB 2.0 VARIANT tests
# ---------------------------------------------------------------------------


def test_duckdb_variant_heterogeneous_catalyst_payloads(tmp_path: Path) -> None:
    store = MarketStore(_make_settings(tmp_path))
    filing_ts = datetime(2026, 12, 17, 10, 0, tzinfo=UTC)
    macro_ts = datetime(2026, 12, 17, 12, 30, tzinfo=UTC)

    filing = CatalystEvent(
        id="cat-filing-1",
        canonical_ids=["NSE:RELIANCE"],
        category="filing",
        title="Board Meeting Outcome",
        occurred_at=filing_ts,
        source="nse",
        payload={
            "category": "filing",
            "headline": "Board Meeting Outcome",
            "filing": {"subject": "Board Meeting Outcome", "exchange": "NSE", "seq_id": 12345},
        },
    )
    macro = CatalystEvent(
        id="cat-macro-1",
        canonical_ids=[],
        category="macro",
        title="India CPI November 2026",
        occurred_at=macro_ts,
        source="mof",
        payload={
            "category": "macro",
            "headline": "India CPI November 2026",
            "cpi": {"value": 4.2, "period": "2026-11", "unit": "pct"},
        },
    )
    store.upsert_catalyst(filing)
    store.upsert_catalyst(macro)

    # Verify the physical columns are native DuckDB 2.0 VARIANT / VARCHAR[].
    with duckdb.connect(str(store.db_path)) as con:
        catalyst_types = dict(
            con.execute(
                "SELECT column_name, data_type FROM duckdb_columns() "
                "WHERE table_name = 'catalysts'"
            ).fetchall()
        )
        fundamentals_types = dict(
            con.execute(
                "SELECT column_name, data_type FROM duckdb_columns() "
                "WHERE table_name = 'fundamentals'"
            ).fetchall()
        )
    assert catalyst_types["payload"] == "VARIANT"
    assert catalyst_types["canonical_ids"].upper().startswith("VARCHAR[]")
    assert fundamentals_types["metrics"] == "VARIANT"

    filing_rows = store.query_catalysts(canonical_id="NSE:RELIANCE")
    assert len(filing_rows) == 1
    filing_row = filing_rows[0]
    assert filing_row["id"] == "cat-filing-1"
    assert filing_row["canonical_ids"] == ["NSE:RELIANCE"]
    assert filing_row["payload"]["filing"]["subject"] == "Board Meeting Outcome"
    assert filing_row["payload"]["filing"]["seq_id"] == 12345
    assert filing_row["payload_category"] == "filing"
    assert filing_row["payload_headline"] == "Board Meeting Outcome"
    assert filing_row["occurred_at"] == "2026-12-17T10:00:00Z"

    macro_rows = store.query_catalysts(category="macro")
    assert len(macro_rows) == 1
    macro_row = macro_rows[0]
    assert macro_row["id"] == "cat-macro-1"
    assert macro_row["canonical_ids"] == []
    assert macro_row["payload"]["cpi"]["value"] == 4.2
    assert macro_row["payload"]["cpi"]["period"] == "2026-11"
    assert macro_row["payload_category"] == "macro"
    assert macro_row["payload_headline"] == "India CPI November 2026"

    # Nested VARIANT extraction through safely parameterized paths.
    assert store.extract_catalyst_field("cat-filing-1", "filing.subject") == "Board Meeting Outcome"
    assert store.extract_catalyst_field("cat-filing-1", "category") == "filing"
    assert store.extract_catalyst_field("cat-macro-1", "cpi.period") == "2026-11"
    cpi_value = store.extract_catalyst_field("cat-macro-1", "cpi.value")
    assert float(cpi_value or "nan") == pytest.approx(4.2)
    assert store.extract_catalyst_field("missing-id", "category") is None
    with pytest.raises(ValueError):
        store.extract_catalyst_field("cat-macro-1", "")

    # Parameterized category filter is injection-safe.
    assert store.query_catalysts(category="macro' OR '1'='1") == []

    # Upserting the same catalyst id updates the VARIANT payload in place.
    store.upsert_catalyst(
        CatalystEvent(
            id="cat-filing-1",
            canonical_ids=["NSE:RELIANCE"],
            category="filing",
            title="Revised Filing",
            occurred_at=filing_ts,
            payload={"category": "filing", "headline": "Revised Filing", "filing": {"seq_id": 999}},
        )
    )
    refreshed = store.query_catalysts(canonical_id="NSE:RELIANCE")
    assert len(refreshed) == 1
    assert refreshed[0]["payload"]["filing"]["seq_id"] == 999
    assert refreshed[0]["payload_headline"] == "Revised Filing"

    # Fundamentals VARIANT round-trip.
    snapshot = FundamentalSnapshot(
        canonical_id="NSE:RELIANCE",
        as_of=datetime(2026, 12, 17, 0, 0, tzinfo=UTC),
        metrics={"valuation": {"pe": 24.5}, "roce_pct": 18.2},
    )
    store.upsert_fundamentals(snapshot)
    fundamentals = store.get_fundamentals("NSE:RELIANCE")
    assert len(fundamentals) == 1
    assert fundamentals[0]["metrics"]["valuation"]["pe"] == 24.5
    assert fundamentals[0]["metrics"]["roce_pct"] == 18.2


# ---------------------------------------------------------------------------
# Parquet lake round-trip + R2 builders
# ---------------------------------------------------------------------------


def test_parquet_roundtrip_and_r2_builders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = MarketStore(_make_settings(tmp_path))
    frame = pd.DataFrame(
        {
            "timestamp": [
                datetime(2026, 12, 16, tzinfo=UTC),
                datetime(2026, 12, 17, tzinfo=UTC),
            ],
            "open": [100.0, 102.0],
            "high": [105.0, 107.0],
            "low": [99.0, 101.0],
            "close": [103.0, 106.0],
            "volume": [1000.0, 1500.0],
        }
    )

    path = store.write_parquet_partition("ohlcv", "NSE_RELIANCE/1d", frame)
    assert path.exists()
    assert path.suffix == ".parquet"
    assert path.is_relative_to(store.parquet_dir)
    assert path.parent == store.parquet_dir / "ohlcv" / "NSE_RELIANCE" / "1d"

    loaded = store.read_parquet_glob("ohlcv")
    assert isinstance(loaded, pd.DataFrame)
    assert len(loaded) == len(frame)
    assert sorted(loaded.columns) == sorted(frame.columns)
    assert sorted(loaded["close"].tolist()) == sorted(frame["close"].tolist())

    narrowed = store.read_parquet_glob("ohlcv", "NSE_RELIANCE/1d/*.parquet")
    assert len(narrowed) == 2
    assert store.read_parquet_glob("does_not_exist").empty

    with pytest.raises(ValueError):
        store.write_parquet_partition("../escape", "x", frame)
    with pytest.raises(ValueError):
        store.write_parquet_partition("ohlcv", "../escape", frame)
    with pytest.raises(ValueError):
        store.write_parquet_partition("ohlcv", "ok/../../escape", frame)
    with pytest.raises(ValueError):
        store.read_parquet_glob("ohlcv", "../*.parquet")

    # Local/default settings do not enable R2.
    default_settings = _make_settings(tmp_path)
    assert default_settings.r2_enabled is False
    with pytest.raises(ValueError):
        store.build_r2_uri("ohlcv")
    with pytest.raises(ValueError):
        store.build_r2_secret_sql()

    r2_settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "r2_data",
        mode="public",
        r2_account_id="acct-123",
        r2_access_key_id="access'key",
        r2_secret_access_key="sec'ret",
        r2_bucket="quantloom-lake",
    )
    assert r2_settings.r2_enabled is True
    r2_store = MarketStore(r2_settings)
    assert r2_store.build_r2_uri("ohlcv") == "r2://quantloom-lake/ohlcv/**/*.parquet"
    assert (
        r2_store.build_r2_uri("ohlcv", "date=2026-12-17/*.parquet")
        == "r2://quantloom-lake/ohlcv/date=2026-12-17/*.parquet"
    )
    secret_sql = r2_store.build_r2_secret_sql()
    assert secret_sql.startswith("CREATE OR REPLACE SECRET ")
    assert "TYPE r2" in secret_sql
    assert "KEY_ID 'access''key'" in secret_sql
    assert "SECRET 'sec''ret'" in secret_sql
    assert "ACCOUNT_ID 'acct-123'" in secret_sql

    # Mocked DuckDB connection verifies the R2 read path without cloud credentials.
    fake_frame = pd.DataFrame({"symbol": ["BTCUSDT"], "close": [94500.0]})

    class FakeResult:
        def df(self) -> pd.DataFrame:
            return fake_frame

    class FakeConnection:
        def __init__(self) -> None:
            self.calls: list[tuple[str, Any]] = []
            self.closed = False

        def execute(self, sql: str, params: Any = None) -> FakeResult:
            self.calls.append((sql, params))
            return FakeResult()

        def close(self) -> None:
            self.closed = True

    fake_connection = FakeConnection()
    monkeypatch.setattr(
        "core.storage.duckdb.connect", lambda *args, **kwargs: fake_connection
    )

    result = r2_store.read_parquet_glob("ohlcv")
    assert result.equals(fake_frame)
    executed_sql = [sql for sql, _ in fake_connection.calls]
    assert any("LOAD httpfs" in sql for sql in executed_sql)
    assert any("TYPE r2" in sql for sql in executed_sql)
    assert "r2://quantloom-lake/ohlcv/**/*.parquet" in json.dumps(
        [params for _, params in fake_connection.calls], default=str
    )
    assert fake_connection.closed is True


# ---------------------------------------------------------------------------
# SQLite user state + public-mode guardrail
# ---------------------------------------------------------------------------


def test_user_state_store_wal_and_crud(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    assert settings.user_db_enabled is True
    store = UserStateStore(settings)
    assert store.db_path == settings.data_dir / "user_state.db"
    assert store.db_path.exists()

    con = sqlite3.connect(store.db_path)
    try:
        journal_mode = con.execute("PRAGMA journal_mode").fetchone()[0]
        tables = {
            row[0]
            for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    finally:
        con.close()
    assert journal_mode.lower() == "wal"
    assert {
        "watchlists",
        "chart_drawings",
        "alert_rules",
        "paper_orders",
        "journal_entries",
        "user_settings",
    } <= tables

    item = WatchlistItem(
        canonical_id="NSE:RELIANCE",
        symbol="RELIANCE",
        asset_class=AssetClass.INDIA_EQUITY,
        notes="' OR 1=1 --",
    )
    saved = store.upsert_watchlist(item)
    assert saved.canonical_id == "NSE:RELIANCE"
    assert saved.asset_class is AssetClass.INDIA_EQUITY
    listed = store.list_watchlists()
    assert len(listed) == 1
    assert listed[0].notes == "' OR 1=1 --"
    assert store.get_watchlist("NSE:RELIANCE") is not None

    store.upsert_watchlist(
        WatchlistItem(canonical_id="NSE:RELIANCE", symbol="RELIANCE", notes="updated")
    )
    assert len(store.list_watchlists()) == 1
    assert store.get_watchlist("NSE:RELIANCE").notes == "updated"

    store.upsert_watchlist(WatchlistItem(canonical_id="CRYPTO:BTCUSDT", symbol="BTCUSDT"))
    assert [entry.canonical_id for entry in store.list_watchlists()] == [
        "NSE:RELIANCE",
        "CRYPTO:BTCUSDT",
    ]

    assert store.delete_watchlist("NSE:RELIANCE") is True
    assert store.delete_watchlist("NSE:RELIANCE") is False
    assert len(store.list_watchlists()) == 1

    store.set_setting("theme", "dark")
    store.set_setting("density", "compact")
    assert store.get_setting("theme") == "dark"
    assert store.list_settings() == {"density": "compact", "theme": "dark"}
    store.set_setting("theme", "light")
    assert store.get_setting("theme") == "light"
    assert store.get_setting("missing") is None
    assert store.delete_setting("theme") is True
    assert store.delete_setting("theme") is False


def test_health_and_local_watchlist_api(tmp_path: Path) -> None:
    application = create_app(_make_settings(tmp_path))
    with TestClient(application) as client:
        health_response = client.get("/api/health")
        assert health_response.status_code == 200
        health = health_response.json()
        assert health["status"] == "ok"
        assert health["mode"] == "local"
        assert health["auth_required"] is False
        assert health["broker_execution_enabled"] is True
        assert health["user_db_enabled"] is True
        assert health["r2_enabled"] is False
        assert str(health["duckdb_version"]).startswith("2.0.")
        assert health["active_ws_channels"] == []

        empty_response = client.get("/api/state/watchlists")
        assert empty_response.status_code == 200
        empty_body = empty_response.json()
        assert set(empty_body) == {"data", "provenance", "warnings"}
        assert empty_body["data"] == []
        assert empty_body["warnings"] == []
        provenance = empty_body["provenance"]
        assert set(provenance) == {"source", "tier", "freshness", "fetched_at", "latency_ms"}
        assert provenance["tier"] in {"free", "byo_api", "cache"}
        assert provenance["freshness"] in {"live", "delayed", "cached", "stale"}
        assert provenance["latency_ms"] >= 0

        post_response = client.post(
            "/api/state/watchlists",
            json={
                "canonical_id": "NSE:RELIANCE",
                "symbol": "RELIANCE",
                "asset_class": "india_equity",
                "notes": "core holding",
            },
        )
        assert post_response.status_code == 200
        post_body = post_response.json()
        assert set(post_body) == {"data", "provenance", "warnings"}
        assert post_body["data"]["canonical_id"] == "NSE:RELIANCE"
        assert post_body["data"]["asset_class"] == "india_equity"

        listed = client.get("/api/state/watchlists").json()["data"]
        assert [item["canonical_id"] for item in listed] == ["NSE:RELIANCE"]

        delete_response = client.delete("/api/state/watchlists/NSE:RELIANCE")
        assert delete_response.status_code == 200
        delete_body = delete_response.json()
        assert delete_body["data"] == {"canonical_id": "NSE:RELIANCE", "deleted": True}
        assert set(delete_body) == {"data", "provenance", "warnings"}

        missing_response = client.delete("/api/state/watchlists/NSE:RELIANCE")
        assert missing_response.status_code == 404
        missing_body = missing_response.json()
        assert set(missing_body) == {"error"}
        assert set(missing_body["error"]) == {"code", "message", "retryable"}
        assert missing_body["error"]["code"] == "WATCHLIST_ITEM_NOT_FOUND"
        assert missing_body["error"]["retryable"] is False

        invalid_response = client.post(
            "/api/state/watchlists", json={"canonical_id": "not a valid id"}
        )
        assert invalid_response.status_code == 422
        invalid_body = invalid_response.json()
        assert set(invalid_body) == {"error"}
        assert invalid_body["error"]["code"] == "VALIDATION_ERROR"
        assert invalid_body["error"]["retryable"] is False

        unknown_response = client.get("/api/does-not-exist")
        assert unknown_response.status_code == 404
        unknown_body = unknown_response.json()
        assert set(unknown_body) == {"error"}
        assert unknown_body["error"]["code"] == "NOT_FOUND"
        assert unknown_body["error"]["retryable"] is False


def test_public_mode_watchlist_routes_return_403(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, mode="public")
    assert settings.user_db_enabled is False
    assert settings.broker_execution_enabled is False
    application = create_app(settings)

    with TestClient(application) as client:
        health = client.get("/api/health").json()
        assert health["mode"] == "public"
        assert health["broker_execution_enabled"] is False
        assert health["user_db_enabled"] is False

        responses = [
            client.get("/api/state/watchlists"),
            client.post("/api/state/watchlists", json={"canonical_id": "NSE:RELIANCE"}),
            client.delete("/api/state/watchlists/NSE:RELIANCE"),
        ]
        for response in responses:
            assert response.status_code == 403
            body = response.json()
            assert set(body) == {"error"}
            assert set(body["error"]) == {"code", "message", "retryable"}
            assert body["error"]["retryable"] is False
            assert "indexeddb" in body["error"]["message"].lower()
            assert "data" not in body
            assert "provenance" not in body

    assert not (tmp_path / "data" / "user_state.db").exists()


# ---------------------------------------------------------------------------
# WebSocket /ws/market hub
# ---------------------------------------------------------------------------


def test_websocket_hub_dedup_broadcast_ping_and_cleanup(tmp_path: Path) -> None:
    application = create_app(_make_settings(tmp_path))
    with TestClient(application) as client:
        hub = application.state.ws_hub
        assert hub.active_channels() == set()
        assert client.portal is not None

        with client.websocket_connect("/ws/market") as ws2:
            with client.websocket_connect("/ws/market") as ws1:
                ws1.send_json({"op": "ping", "channels": []})
                pong = ws1.receive_json()
                assert pong["op"] == "pong"
                assert pong["channel"] == ""
                assert pong["payload"] == {}
                assert set(pong) == {"op", "channel", "payload", "ts"}
                assert pong["ts"].endswith("Z")

                for ws in (ws1, ws2):
                    ws.send_json({"op": "subscribe", "channels": ["CRYPTO:BTCUSDT"]})
                    ws.send_json({"op": "ping", "channels": []})
                    assert ws.receive_json()["op"] == "pong"

                # Both sockets subscribed to the same channel; hub deduplicates it.
                assert hub.active_channels() == {"CRYPTO:BTCUSDT"}
                assert len(hub.active_channels()) == 1
                assert hub.subscriber_count("CRYPTO:BTCUSDT") == 2
                health = client.get("/api/health").json()
                assert health["active_ws_channels"] == ["CRYPTO:BTCUSDT"]

                # Duplicate subscribe from same connection is idempotent.
                ws1.send_json({"op": "subscribe", "channels": ["CRYPTO:BTCUSDT"]})
                ws1.send_json({"op": "ping", "channels": []})
                assert ws1.receive_json()["op"] == "pong"
                assert hub.subscriber_count("CRYPTO:BTCUSDT") == 2

                # Broadcast reaches both clients.
                sent = client.portal.call(
                    hub.broadcast,
                    "CRYPTO:BTCUSDT",
                    {"price": 94500.0, "change_pct": 1.25, "source": "test"},
                )
                assert sent == 2
                for ws in (ws1, ws2):
                    tick = ws.receive_json()
                    assert set(tick) == {"op", "channel", "payload", "ts"}
                    assert tick["op"] == "tick"
                    assert tick["channel"] == "CRYPTO:BTCUSDT"
                    assert tick["payload"]["price"] == 94500.0
                    assert tick["payload"]["source"] == "test"
                    assert tick["ts"].endswith("Z")

                # Broadcast to a channel with no subscribers is a no-op.
                assert (
                    client.portal.call(
                        hub.broadcast, "NSE:NIFTY50", {"price": 25000.0}
                    )
                    == 0
                )

                # Unsubscribe removes only that connection; channel stays active for the other.
                ws1.send_json({"op": "unsubscribe", "channels": ["CRYPTO:BTCUSDT"]})
                ws1.send_json({"op": "ping", "channels": []})
                assert ws1.receive_json()["op"] == "pong"
                assert hub.active_channels() == {"CRYPTO:BTCUSDT"}
                assert hub.subscriber_count("CRYPTO:BTCUSDT") == 1
                ws2.send_json({"op": "ping", "channels": []})
                assert ws2.receive_json()["op"] == "pong"

                # Re-subscribe ws1 so both are active when ws1 disconnects next.
                ws1.send_json({"op": "subscribe", "channels": ["CRYPTO:BTCUSDT"]})
                ws1.send_json({"op": "ping", "channels": []})
                assert ws1.receive_json()["op"] == "pong"
                assert hub.subscriber_count("CRYPTO:BTCUSDT") == 2

            # ws1 disconnected; channel must remain active until ws2 also disconnects.
            assert _wait_until(lambda: hub.subscriber_count("CRYPTO:BTCUSDT") == 1)
            assert hub.active_channels() == {"CRYPTO:BTCUSDT"}
            sent = client.portal.call(
                hub.broadcast, "CRYPTO:BTCUSDT", {"price": 94501.0, "source": "test"}
            )
            assert sent == 1
            tick = ws2.receive_json()
            assert tick["op"] == "tick"
            assert tick["payload"]["price"] == 94501.0

        assert _wait_until(lambda: hub.active_channels() == set())
        assert client.get("/api/health").json()["active_ws_channels"] == []

    # Protocol error frames keep the socket open (unless violations repeat).
    with TestClient(application) as client:
        with client.websocket_connect("/ws/market") as ws:
            ws.send_text("{not-json")
            error = ws.receive_json()
            assert set(error) == {"op", "channel", "payload", "ts"}
            assert error["op"] == "error"
            assert error["channel"] == ""
            assert set(error["payload"]) == {"code", "message", "retryable"}
            assert error["payload"]["retryable"] is False

            ws.send_json({"op": "subscribe", "channels": ["bad-channel"]})
            invalid = ws.receive_json()
            assert invalid["op"] == "error"
            assert invalid["channel"] == "bad-channel"
            assert invalid["payload"]["code"] == "INVALID_CHANNEL"
            assert client.app.state.ws_hub.active_channels() == set()

            ws.send_json({"op": "ping", "channels": []})
            assert ws.receive_json()["op"] == "pong"
            assert client.app.state.ws_hub.connection_count() == 1

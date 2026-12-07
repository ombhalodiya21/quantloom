from __future__ import annotations

import ast
import io
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow.parquet as pq
from fastapi.testclient import TestClient

from app import main
from app.data.quality import evaluate_bars_quality
from app.quant.greeks import build_nfo_options_chain


def test_m5_modules_have_no_float_calls() -> None:
    app_root = Path(__file__).resolve().parents[1] / "app"
    for rel in ("quant/greeks.py", "data/quality.py", "data/catalog.py"):
        src = (app_root / rel).read_text(encoding="utf-8")
        tree = ast.parse(src)
        float_calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "float"
        ]
        assert float_calls == [], f"Unexpected float() calls in {rel}"


def test_data_quality_engine_detects_gaps_outliers_and_staleness() -> None:
    now = datetime.now(UTC)
    base_ts = int((now - timedelta(hours=20)).timestamp())

    clean_bars = [
        {
            "timestamp": base_ts + i * 3600,
            "open": 100.0 + i * 0.2,
            "high": 101.0 + i * 0.2,
            "low": 99.5 + i * 0.2,
            "close": 100.5 + i * 0.2,
            "volume": 1200.0 + i * 10,
        }
        for i in range(21)
    ]
    clean_rep = evaluate_bars_quality(bars=clean_bars, timeframe="1h", now_utc=now)
    assert clean_rep["quality_badge"] == "INSTITUTIONAL A+"
    assert clean_rep["coverage_pct"] == 100.0
    assert clean_rep["missing_bars_count"] == 0
    assert clean_rep["outlier_spikes_count"] == 0

    # Inject a 3-bar gap, a zero-volume bar, and an extreme >15sigma spike
    skip_ts = {base_ts + 4 * 3600, base_ts + 5 * 3600}
    gapped_bars = [b.copy() for b in clean_bars if b["timestamp"] not in skip_ts]
    gapped_bars[2]["volume"] = 0
    gapped_bars[10]["close"] = gapped_bars[9]["close"] * 3.5  # >250% single-bar shock

    bad_rep = evaluate_bars_quality(bars=gapped_bars, timeframe="1h", now_utc=now)
    assert bad_rep["missing_bars_count"] >= 2
    assert len(bad_rep["gap_intervals"]) >= 1
    assert bad_rep["zero_volume_bars"] == 1
    assert bad_rep["outlier_spikes_count"] >= 1
    assert bad_rep["coverage_pct"] < 98.0
    assert bad_rep["quality_badge"] == "GAPS DETECTED"

    # Old un-historical dataset becomes STALE
    stale_rep = evaluate_bars_quality(
        bars=clean_bars,
        timeframe="1h",
        now_utc=now + timedelta(hours=48),
        is_historical=False,
    )
    assert stale_rep["quality_badge"] == "STALE"


def test_nfo_options_chain_greeks_and_pcr() -> None:
    chain = build_nfo_options_chain(symbol="NIFTY50")
    assert chain["pcr_oi"] > 0
    assert chain["pcr_volume"] > 0
    assert len(chain["rows"]) == 13
    for row in chain["rows"]:
        assert 0.0 <= row["call_delta"] <= 1.0
        assert -1.0 <= row["put_delta"] <= 0.0
        assert row["call_ltp"] > 0
        assert row["put_ltp"] > 0
        assert row["call_oi"] > 0
        assert row["put_oi"] > 0


def test_data_marketplace_endpoints_search_preview_and_parquet_export() -> None:
    with TestClient(main.app) as client:
        # 5-category catalog filtering
        all_ds = client.get("/api/datasets")
        assert all_ds.status_code == 200
        categories = {d["category"] for d in all_ds.json()}
        assert {
            "SPOT_EQUITIES",
            "FUTURES_PERPS",
            "OPTIONS_GREEKS",
            "FUNDAMENTALS",
            "ALTERNATIVE_SENTIMENT",
        }.issubset(categories)

        # Symbol Search
        search = client.get("/api/datasets/symbols/search", params={"q": "NIFTY"})
        assert search.status_code == 200
        matches = search.json()
        assert any("NIFTY" in m["symbol"] for m in matches)

        # Options preview with Quality & PCR
        opt_prev = client.get(
            "/api/datasets/kotak-nfo-fno-scrip/preview",
            params={"symbol": "NIFTY50", "timeframe": "1h", "limit": 60},
        )
        assert opt_prev.status_code == 200, opt_prev.text
        opt_body = opt_prev.json()
        assert opt_body["quality"]["quality_badge"] in {
            "INSTITUTIONAL A+",
            "VERIFIED",
            "GAPS DETECTED",
            "STALE",
        }
        assert opt_body["options_chain"]["pcr_oi"] > 0
        assert len(opt_body["options_chain"]["rows"]) >= 5

        # Futures funding & OI preview
        fut_prev = client.get(
            "/api/datasets/binance-perp-ohlcv/preview",
            params={"symbol": "BTCUSDT", "timeframe": "1h", "limit": 40},
        )
        assert fut_prev.status_code == 200
        assert fut_prev.json()["futures_metrics"]["open_interest"] > 0

        # Fundamentals preview
        fund_prev = client.get(
            "/api/datasets/finnhub-fx-fundamentals/preview",
            params={"symbol": "AAPL", "timeframe": "1d", "limit": 30},
        )
        assert fund_prev.status_code == 200
        assert fund_prev.json()["fundamentals"]["pe_ratio"] > 0

        # Alternative Sentiment preview
        alt_prev = client.get(
            "/api/datasets/quantloom-synthetic-stress/preview",
            params={"symbol": "SPY", "timeframe": "1h", "limit": 40},
        )
        assert alt_prev.status_code == 200
        assert alt_prev.json()["sentiment"]["regime"]

        # Parquet export & PyArrow verification
        pq_res = client.get(
            "/api/datasets/binance-spot-ohlcv/export",
            params={"symbol": "BTCUSDT", "timeframe": "1h", "format": "parquet", "limit": 25},
        )
        assert pq_res.status_code == 200, pq_res.text
        assert "application/vnd.apache.parquet" in pq_res.headers["content-type"]
        table = pq.read_table(io.BytesIO(pq_res.content))
        assert table.num_rows == 25
        assert set(["timestamp", "open", "high", "low", "close", "volume"]).issubset(
            set(table.column_names)
        )

        # CSV & JSON exports
        csv_res = client.get(
            "/api/datasets/binance-spot-ohlcv/export",
            params={"symbol": "BTCUSDT", "timeframe": "1h", "format": "csv", "limit": 15},
        )
        assert csv_res.status_code == 200
        assert "timestamp,open,high,low,close,volume" in csv_res.text

        # Path-traversal guard
        bad_res = client.get(
            "/api/datasets/binance-spot-ohlcv/export",
            params={"symbol": "../../etc/passwd", "format": "csv"},
        )
        assert bad_res.status_code == 400

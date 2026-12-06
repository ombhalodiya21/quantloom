"""Data Library & Datasets Marketplace catalog, preview, and rate-limited CSV/JSON export."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from ..market_data.hub import generate_fallback_candles
from ..security import SlidingWindowRateLimiter
from .sanitizer import sanitize_filename_token

router = APIRouter(tags=["datasets"])

dataset_export_limiter = SlidingWindowRateLimiter(max_requests=25, window_seconds=60)

DATASETS_CATALOG: list[dict[str, Any]] = [
    {
        "id": "binance-spot-ohlcv",
        "name": "Binance Spot OHLCV & Microstructure",
        "provider": "binance",
        "asset_class": "CRYPTO",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "2017-08 -> Live (WS API v3)",
        "byok_required": False,
        "byok_badge": "Public Spot + Optional BYOK",
        "description": (
            "Normalized Binance Spot candlesticks with base/quote volume and millisecond-aligned "
            "deterministic replay."
        ),
        "symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC epoch seconds)"},
            {"name": "open", "type": "float64 / Decimal price"},
            {"name": "high", "type": "float64 / Decimal price"},
            {"name": "low", "type": "float64 / Decimal price"},
            {"name": "close", "type": "float64 / Decimal price"},
            {"name": "volume", "type": "float64 base asset volume"},
        ],
    },
    {
        "id": "binance-perp-ohlcv",
        "name": "Binance USD-M Perpetual OHLCV",
        "provider": "binance",
        "asset_class": "CRYPTO",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "2019-09 -> Live",
        "byok_required": False,
        "byok_badge": "Public Market + Funding Spec",
        "description": (
            "Continuous USDT perpetual bars modeled with maker/taker and funding schedules."
        ),
        "symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC epoch seconds)"},
            {"name": "open", "type": "float64 mark/last open"},
            {"name": "high", "type": "float64 period high"},
            {"name": "low", "type": "float64 period low"},
            {"name": "close", "type": "float64 period close"},
            {"name": "volume", "type": "float64 contract volume"},
        ],
    },
    {
        "id": "kotak-nse-equity-ohlcv",
        "name": "Kotak Neo NSE Cash Equities & Scrip Master",
        "provider": "kotak_neo",
        "asset_class": "INDIA_NSE_NFO",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "2021-01 -> Live IST",
        "byok_required": True,
        "byok_badge": "BYOK (SEBI Daily TOTP)",
        "description": (
            "Indian NSE Cash Market OHLCV paired with daily Scrip Master lot/tick metadata and "
            "April 2026 CNC/MIS STT assumptions."
        ),
        "symbols": ["RELIANCE.NS", "TCS.NS", "^NSEI"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC / IST mapped)"},
            {"name": "open", "type": "INR price"},
            {"name": "high", "type": "INR price"},
            {"name": "low", "type": "INR price"},
            {"name": "close", "type": "INR price"},
            {"name": "volume", "type": "Shares traded"},
        ],
    },
    {
        "id": "kotak-nfo-fno-scrip",
        "name": "Kotak Neo NFO Futures & Options Scrip Series",
        "provider": "kotak_neo",
        "asset_class": "INDIA_NSE_NFO",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "2023-01 -> Live IST",
        "byok_required": True,
        "byok_badge": "BYOK (Static IPv4 + Algo ID)",
        "description": (
            "Index derivative series calibrated for SEBI April 2026 F&O STT, freeze-quantity lot "
            "slicing, and NSE 2026 holiday calendar."
        ),
        "symbols": ["^NSEI"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC epoch seconds)"},
            {"name": "open", "type": "Index / Contract open"},
            {"name": "high", "type": "Period high"},
            {"name": "low", "type": "Period low"},
            {"name": "close", "type": "Period close"},
            {"name": "volume", "type": "Contracts traded"},
        ],
    },
    {
        "id": "alpaca-iex-us-equities",
        "name": "Alpaca IEX US Equities & ETFs",
        "provider": "alpaca",
        "asset_class": "US_EQUITIES",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "2016-01 -> Live",
        "byok_required": True,
        "byok_badge": "BYOK (Alpaca Key)",
        "description": (
            "Adjusted US stock and ETF OHLCV series aligned to NYSE/NASDAQ trading hours."
        ),
        "symbols": ["SPY", "NVDA", "AAPL"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC epoch seconds)"},
            {"name": "open", "type": "USD split-adjusted"},
            {"name": "high", "type": "USD split-adjusted"},
            {"name": "low", "type": "USD split-adjusted"},
            {"name": "close", "type": "USD split-adjusted"},
            {"name": "volume", "type": "Share volume"},
        ],
    },
    {
        "id": "finnhub-fx-fundamentals",
        "name": "Finnhub G10 FX & Cross-Asset Quotes",
        "provider": "finnhub",
        "asset_class": "FX_MACRO",
        "resolutions": ["15m", "1h", "1d"],
        "history_span": "2018-01 -> Live",
        "byok_required": True,
        "byok_badge": "BYOK (Finnhub Key)",
        "description": "Global FX pairs, macro commodities, and cross-asset benchmark rates.",
        "symbols": ["EUR/USD", "GBP/USD", "USD/JPY", "GC=F"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC epoch seconds)"},
            {"name": "open", "type": "Quote rate"},
            {"name": "high", "type": "Period high"},
            {"name": "low", "type": "Period low"},
            {"name": "close", "type": "Period close"},
            {"name": "volume", "type": "Tick activity"},
        ],
    },
    {
        "id": "quantloom-synthetic-stress",
        "name": "QuantLoom Synthetic Deterministic Stress Series",
        "provider": "auto",
        "asset_class": "SYNTHETIC",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "Deterministic Offline",
        "byok_required": False,
        "byok_badge": "Built-In (No Key Required)",
        "description": (
            "Zero-dependency deterministic multi-regime OHLCV generator for offline CI tests, "
            "sandboxed notebooks, and slippage stress checks."
        ),
        "symbols": ["BTCUSDT", "ETHUSDT", "^NSEI", "SPY", "GC=F"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC epoch seconds)"},
            {"name": "open", "type": "Synthetic open"},
            {"name": "high", "type": "Synthetic high"},
            {"name": "low", "type": "Synthetic low"},
            {"name": "close", "type": "Synthetic close"},
            {"name": "volume", "type": "Synthetic volume"},
        ],
    },
]

_DATASETS_BY_ID: dict[str, dict[str, Any]] = {d["id"]: d for d in DATASETS_CATALOG}


@router.get("/api/datasets")
async def list_datasets(request: Request) -> list[dict[str, Any]]:
    registry = request.app.state.market_registry
    status_by_name = {s.provider: s for s in registry.provider_statuses()}
    out: list[dict[str, Any]] = []
    for ds in DATASETS_CATALOG:
        st = status_by_name.get(ds["provider"])
        out.append(
            {
                **ds,
                "provider_configured": st.configured if st else True,
                "provider_mode": st.label if st else "synthetic",
            }
        )
    return out


@router.get("/api/datasets/{dataset_id}")
async def get_dataset_detail(dataset_id: str, request: Request) -> dict[str, Any]:
    ds = _DATASETS_BY_ID.get(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    registry = request.app.state.market_registry
    status_by_name = {s.provider: s for s in registry.provider_statuses()}
    st = status_by_name.get(ds["provider"])
    return {
        **ds,
        "provider_configured": st.configured if st else True,
        "provider_mode": st.label if st else "synthetic",
    }


async def _load_dataset_bars(
    *,
    dataset_id: str,
    symbol: str | None,
    timeframe: str,
    limit: int,
    request: Request,
) -> tuple[dict[str, Any], str, list[dict[str, Any]], bool]:
    ds = _DATASETS_BY_ID.get(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    chosen_sym = (symbol or ds["symbols"][0]).strip().upper()
    if dataset_id == "quantloom-synthetic-stress":
        bars = generate_fallback_candles(chosen_sym, timeframe=timeframe, limit=limit)
        return ds, chosen_sym, [b.model_dump() for b in bars], True

    registry = request.app.state.market_registry
    try:
        _prov, bars, _status, fallback = await registry.get_candles(
            chosen_sym, timeframe=timeframe, provider_name=ds["provider"], limit=limit
        )
    except Exception:
        bars = generate_fallback_candles(chosen_sym, timeframe=timeframe, limit=limit)
        fallback = True
    return ds, chosen_sym, [b.model_dump() for b in bars[-limit:]], fallback


@router.get("/api/datasets/{dataset_id}/preview")
async def preview_dataset(
    dataset_id: str,
    request: Request,
    symbol: str | None = Query(default=None),
    timeframe: Literal["1m", "5m", "15m", "1h", "1d"] = Query(default="1h"),
    limit: int = Query(default=200, ge=10, le=500),
) -> dict[str, Any]:
    ds, chosen_sym, bars, fallback = await _load_dataset_bars(
        dataset_id=dataset_id, symbol=symbol, timeframe=timeframe, limit=limit, request=request
    )
    return {
        "dataset": ds,
        "symbol": chosen_sym,
        "timeframe": timeframe,
        "fallback": fallback,
        "bar_count": len(bars),
        "bars": bars,
    }


@router.get("/api/datasets/{dataset_id}/export")
async def export_dataset(
    dataset_id: str,
    request: Request,
    format: Literal["csv", "json"] = Query(default="csv"),
    symbol: str | None = Query(default=None),
    timeframe: Literal["1m", "5m", "15m", "1h", "1d"] = Query(default="1h"),
    limit: int = Query(default=200, ge=10, le=500),
) -> Response:
    client = request.client.host if request.client else "unknown"
    await dataset_export_limiter.check(f"dataset-export:{client}")

    ds, chosen_sym, bars, _fb = await _load_dataset_bars(
        dataset_id=dataset_id, symbol=symbol, timeframe=timeframe, limit=limit, request=request
    )
    safe_ds = sanitize_filename_token(ds["id"], fallback="dataset")
    safe_sym = sanitize_filename_token(chosen_sym.lower(), fallback="symbol")
    safe_tf = sanitize_filename_token(timeframe, fallback="1h")
    filename = f"quantloom-{safe_ds}-{safe_sym}-{safe_tf}.{format}"

    if format == "json":
        payload = json.dumps({"dataset": ds["id"], "symbol": chosen_sym, "bars": bars}, indent=2)
        return Response(
            content=payload,
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["timestamp", "open", "high", "low", "close", "volume"])
    writer.writeheader()
    for row in bars:
        writer.writerow(
            {
                "timestamp": row["timestamp"],
                "open": row["open"],
                "high": row["high"],
                "low": row["low"],
                "close": row["close"],
                "volume": row["volume"],
            }
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )

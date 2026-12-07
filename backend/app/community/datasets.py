"""Data Library & Datasets Marketplace catalog, quality analysis, and multi-format exports."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Literal

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from ..data import (
    UNIFIED_DATASETS,
    build_alternative_sentiment,
    build_fundamentals_snapshot,
    build_futures_metrics,
    evaluate_bars_quality,
    get_dataset_entry,
    list_unified_datasets,
    search_symbols,
)
from ..execution.reconciler import to_decimal
from ..market_data.hub import generate_fallback_candles
from ..quant.greeks import build_nfo_options_chain
from ..security import SlidingWindowRateLimiter
from .sanitizer import sanitize_filename_token

router = APIRouter(tags=["datasets"])

dataset_export_limiter = SlidingWindowRateLimiter(max_requests=25, window_seconds=60)
DATASETS_CATALOG = UNIFIED_DATASETS
_DATASETS_BY_ID: dict[str, dict[str, Any]] = {d["id"]: d for d in DATASETS_CATALOG}


def _enrich_provider_state(ds: dict[str, Any], request: Request) -> dict[str, Any]:
    registry = getattr(request.app.state, "market_registry", None)
    if registry is None:
        return ds
    status_by_name = {s.provider: s for s in registry.provider_statuses()}
    st = status_by_name.get(ds["provider"])
    return {
        **ds,
        "provider_configured": st.configured if st else ds["provider_configured"],
        "provider_mode": st.label if st else ds["provider_mode"],
    }


def _validate_safe_symbol(symbol: str | None) -> str | None:
    if symbol is None:
        return None
    raw = symbol.strip()
    if any(tok in raw for tok in ("..", "\\", "\x00", ";", "|", "$(")) or raw.startswith("/"):
        raise HTTPException(status_code=400, detail="Invalid symbol parameter.")
    return raw


@router.get("/api/datasets")
async def list_datasets(
    request: Request,
    asset_class: str = Query(default=""),
    category: str = Query(default=""),
    provider: str = Query(default=""),
    byok: str = Query(default=""),
) -> list[dict[str, Any]]:
    items = list_unified_datasets(
        asset_class=asset_class,
        category=category,
        provider=provider,
        byok=byok,
    )
    return [_enrich_provider_state(ds, request) for ds in items]


@router.get("/api/datasets/symbols/search")
async def search_dataset_symbols(
    q: str = Query(default="", max_length=64),
    asset_class: str = Query(default="", max_length=40),
) -> list[dict[str, Any]]:
    return search_symbols(q=q, asset_class=asset_class)


@router.get("/api/datasets/{dataset_id}")
async def get_dataset_detail(dataset_id: str, request: Request) -> dict[str, Any]:
    ds = get_dataset_entry(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return _enrich_provider_state(ds, request)


async def _load_dataset_bars(
    *,
    dataset_id: str,
    symbol: str | None,
    timeframe: str,
    limit: int,
    request: Request,
) -> tuple[dict[str, Any], str, list[dict[str, Any]], bool]:
    ds = get_dataset_entry(dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    safe_sym = _validate_safe_symbol(symbol)
    chosen_sym = (safe_sym or ds["symbols"][0]).strip().upper()
    if dataset_id == "quantloom-synthetic-stress":
        bars = generate_fallback_candles(chosen_sym, timeframe=timeframe, limit=limit)
        return _enrich_provider_state(ds, request), chosen_sym, [b.model_dump() for b in bars], True

    registry = request.app.state.market_registry
    try:
        _prov, bars, _status, fallback = await registry.get_candles(
            chosen_sym, timeframe=timeframe, provider_name=ds["provider"], limit=limit
        )
    except Exception:
        bars = generate_fallback_candles(chosen_sym, timeframe=timeframe, limit=limit)
        fallback = True
    return (
        _enrich_provider_state(ds, request),
        chosen_sym,
        [b.model_dump() for b in bars[-limit:]],
        fallback,
    )


@router.get("/api/datasets/{dataset_id}/preview")
async def preview_dataset(
    dataset_id: str,
    request: Request,
    symbol: str | None = Query(default=None),
    timeframe: Literal["1m", "5m", "15m", "1h", "1d"] = Query(default="1h"),
    limit: int = Query(default=300, ge=10, le=500),
) -> dict[str, Any]:
    ds, chosen_sym, bars, fallback = await _load_dataset_bars(
        dataset_id=dataset_id, symbol=symbol, timeframe=timeframe, limit=limit, request=request
    )
    quality = evaluate_bars_quality(
        bars=bars,
        timeframe=timeframe,
        is_historical=bool(ds.get("is_historical", False)),
    )
    cat = str(ds.get("category", ""))
    last_close = to_decimal(bars[-1]["close"]) if bars else None
    options_chain = (
        build_nfo_options_chain(symbol=chosen_sym, spot_override=last_close)
        if cat == "OPTIONS_GREEKS"
        else None
    )
    futures_metrics = (
        build_futures_metrics(chosen_sym, bars=bars) if cat == "FUTURES_PERPS" else None
    )
    fundamentals = build_fundamentals_snapshot(chosen_sym) if cat == "FUNDAMENTALS" else None
    sentiment = (
        build_alternative_sentiment(chosen_sym) if cat == "ALTERNATIVE_SENTIMENT" else None
    )

    return {
        "dataset": {
            **ds,
            "quality_badge": quality["quality_badge"],
            "coverage_pct": quality["coverage_pct"],
        },
        "symbol": chosen_sym,
        "timeframe": timeframe,
        "fallback": fallback,
        "bar_count": len(bars),
        "bars": bars,
        "quality": quality,
        "options_chain": options_chain,
        "futures_metrics": futures_metrics,
        "fundamentals": fundamentals,
        "sentiment": sentiment,
    }


@router.get("/api/datasets/{dataset_id}/export")
async def export_dataset(
    dataset_id: str,
    request: Request,
    format: Literal["csv", "json", "parquet"] = Query(default="csv"),
    symbol: str | None = Query(default=None),
    timeframe: Literal["1m", "5m", "15m", "1h", "1d"] = Query(default="1h"),
    limit: int = Query(default=300, ge=10, le=500),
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

    if format == "parquet":
        df = pd.DataFrame(
            [
                {
                    "timestamp": int(r["timestamp"]),
                    "open": r["open"],
                    "high": r["high"],
                    "low": r["low"],
                    "close": r["close"],
                    "volume": r["volume"],
                }
                for r in bars
            ]
        )
        pbuf = io.BytesIO()
        df.to_parquet(pbuf, engine="pyarrow", index=False)
        return Response(
            content=pbuf.getvalue(),
            media_type="application/vnd.apache.parquet",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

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

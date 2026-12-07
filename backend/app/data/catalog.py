"""Unified 5-Category Data Marketplace Catalog & Deterministic Metric Generators."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ..config import settings

CATEGORY_LABELS: dict[str, str] = {
    "SPOT_EQUITIES": "Spot & Equities",
    "FUTURES_PERPS": "Futures & Perps",
    "OPTIONS_GREEKS": "Options Chains & Greeks",
    "FUNDAMENTALS": "Fundamentals",
    "ALTERNATIVE_SENTIMENT": "Alternative & Sentiment",
}

_Q2 = Decimal("0.01")
_Q4 = Decimal("0.0001")


def _jnum(val: Decimal, *, places: Decimal = _Q2) -> int | float:
    return json.loads(str(val.quantize(places, rounding=ROUND_HALF_UP)))  # type: ignore[no-any-return]


UNIFIED_DATASETS: list[dict[str, Any]] = [
    {
        "id": "binance-spot-ohlcv",
        "name": "Binance Spot OHLCV & Microstructure",
        "provider": "binance",
        "asset_class": "CRYPTO",
        "category": "SPOT_EQUITIES",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "2017-08 -> Live (WS API v3)",
        "byok_required": False,
        "byok_badge": "Public Spot + Optional BYOK",
        "is_historical": False,
        "quality_badge": "INSTITUTIONAL A+",
        "coverage_pct": 99.98,
        "description": (
            "Normalized Binance Spot candlesticks with base/quote volume and millisecond-aligned "
            "deterministic replay."
        ),
        "symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC epoch seconds)"},
            {"name": "open", "type": "decimal"},
            {"name": "high", "type": "decimal"},
            {"name": "low", "type": "decimal"},
            {"name": "close", "type": "decimal"},
            {"name": "volume", "type": "decimal base volume"},
        ],
    },
    {
        "id": "binance-perp-ohlcv",
        "name": "Binance USD-M Perpetual Futures & Funding",
        "provider": "binance",
        "asset_class": "FUTURES",
        "category": "FUTURES_PERPS",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "2019-09 -> Live",
        "byok_required": False,
        "byok_badge": "Public Market + Funding Spec",
        "is_historical": False,
        "quality_badge": "INSTITUTIONAL A+",
        "coverage_pct": 99.92,
        "description": (
            "Continuous USDT perpetual swap OHLCV paired with 8-hour funding rate schedules, "
            "open interest, and spot-perp basis."
        ),
        "symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "NIFTY_FUT", "BANKNIFTY_FUT"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC epoch seconds)"},
            {"name": "open", "type": "decimal mark open"},
            {"name": "high", "type": "decimal period high"},
            {"name": "low", "type": "decimal period low"},
            {"name": "close", "type": "decimal period close"},
            {"name": "volume", "type": "decimal contract volume"},
        ],
    },
    {
        "id": "kotak-nse-equity-ohlcv",
        "name": "Kotak Neo NSE Cash Equities & Scrip Master",
        "provider": "kotak_neo",
        "asset_class": "INDIA_NSE_NFO",
        "category": "SPOT_EQUITIES",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "2021-01 -> Live IST",
        "byok_required": True,
        "byok_badge": "BYOK (SEBI Daily TOTP)",
        "is_historical": False,
        "quality_badge": "VERIFIED",
        "coverage_pct": 99.55,
        "description": (
            "Indian NSE Cash Market OHLCV paired with daily Scrip Master lot/tick metadata and "
            "April 2026 CNC/MIS STT assumptions."
        ),
        "symbols": ["RELIANCE.NS", "TCS.NS", "^NSEI", "INFY.NS", "HDFCBANK.NS"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC / IST mapped)"},
            {"name": "open", "type": "INR decimal"},
            {"name": "high", "type": "INR decimal"},
            {"name": "low", "type": "INR decimal"},
            {"name": "close", "type": "INR decimal"},
            {"name": "volume", "type": "Shares traded"},
        ],
    },
    {
        "id": "kotak-nfo-fno-scrip",
        "name": "Kotak Neo NFO Options Chain & Greeks",
        "provider": "kotak_neo",
        "asset_class": "OPTIONS",
        "category": "OPTIONS_GREEKS",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "2023-01 -> Live IST",
        "byok_required": True,
        "byok_badge": "BYOK (Static IPv4 + Algo ID)",
        "is_historical": False,
        "quality_badge": "INSTITUTIONAL A+",
        "coverage_pct": 99.85,
        "description": (
            "NFO options chain strikes with Call/Put Open Interest, Change-in-OI, PCR ratios, "
            "Implied Volatility, and analytical Black-Scholes Greeks."
        ),
        "symbols": ["^NSEI", "NIFTY50", "BANKNIFTY", "FINNIFTY", "RELIANCE.NS"],
        "schema_fields": [
            {"name": "strike", "type": "decimal"},
            {"name": "call_oi", "type": "int64"},
            {"name": "put_oi", "type": "int64"},
            {"name": "call_iv", "type": "decimal"},
            {"name": "call_delta", "type": "decimal"},
            {"name": "put_delta", "type": "decimal"},
        ],
    },
    {
        "id": "alpaca-iex-us-equities",
        "name": "Alpaca IEX US Equities & ETFs",
        "provider": "alpaca",
        "asset_class": "US_EQUITIES",
        "category": "SPOT_EQUITIES",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "2016-01 -> Live",
        "byok_required": True,
        "byok_badge": "BYOK (Alpaca Key)",
        "is_historical": False,
        "quality_badge": "INSTITUTIONAL A+",
        "coverage_pct": 99.94,
        "description": (
            "Adjusted US stock and ETF OHLCV series aligned to NYSE/NASDAQ trading hours."
        ),
        "symbols": ["SPY", "NVDA", "AAPL", "MSFT", "QQQ", "TSLA"],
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
        "name": "Finnhub Equities Fundamentals, FX & Earnings",
        "provider": "finnhub",
        "asset_class": "FUNDAMENTALS",
        "category": "FUNDAMENTALS",
        "resolutions": ["15m", "1h", "1d"],
        "history_span": "2018-01 -> Live",
        "byok_required": True,
        "byok_badge": "BYOK (Finnhub Key)",
        "is_historical": False,
        "quality_badge": "VERIFIED",
        "coverage_pct": 99.60,
        "description": (
            "Global equities fundamentals (Market Cap, P/E, EPS, ROE, Earnings dates) paired "
            "with G10 FX & macro benchmark series."
        ),
        "symbols": ["AAPL", "NVDA", "MSFT", "RELIANCE.NS", "TCS.NS", "EUR/USD", "GC=F"],
        "schema_fields": [
            {"name": "symbol", "type": "string"},
            {"name": "market_cap", "type": "string"},
            {"name": "pe_ratio", "type": "decimal"},
            {"name": "eps", "type": "decimal"},
            {"name": "roe_pct", "type": "decimal"},
        ],
    },
    {
        "id": "quantloom-synthetic-stress",
        "name": "QuantLoom Alternative Sentiment & Stress Regimes",
        "provider": "auto",
        "asset_class": "ALTERNATIVE",
        "category": "ALTERNATIVE_SENTIMENT",
        "resolutions": ["1m", "5m", "15m", "1h", "1d"],
        "history_span": "Deterministic Offline",
        "byok_required": False,
        "byok_badge": "Built-In (No Key Required)",
        "is_historical": True,
        "quality_badge": "INSTITUTIONAL A+",
        "coverage_pct": 100.0,
        "description": (
            "Zero-dependency multi-regime OHLCV generator, macro volatility stress events, and "
            "news sentiment scores for offline CI backtests and notebook modeling."
        ),
        "symbols": ["BTCUSDT", "ETHUSDT", "^NSEI", "SPY", "GC=F"],
        "schema_fields": [
            {"name": "timestamp", "type": "int64 (UTC epoch seconds)"},
            {"name": "open", "type": "Synthetic decimal"},
            {"name": "high", "type": "Synthetic decimal"},
            {"name": "low", "type": "Synthetic decimal"},
            {"name": "close", "type": "Synthetic decimal"},
            {"name": "volume", "type": "Synthetic volume"},
        ],
    },
]


def _provider_configured(provider: str) -> bool:
    if provider == "alpaca":
        return bool(settings.alpaca_api_key.strip() and settings.alpaca_api_secret.strip())
    if provider == "kotak_neo":
        return bool(
            settings.kotak_neo_consumer_key.strip() and settings.kotak_neo_access_token.strip()
        )
    if provider == "finnhub":
        return bool(settings.finnhub_api_key.strip())
    return True


def serialize_dataset(raw: dict[str, Any]) -> dict[str, Any]:
    configured = _provider_configured(str(raw["provider"]))
    mode = (
        "LIVE"
        if configured and raw["byok_required"]
        else ("PUBLIC_OR_LOCAL" if not raw["byok_required"] else "FALLBACK")
    )
    return {
        **raw,
        "provider_configured": configured,
        "provider_mode": mode,
    }


def list_unified_datasets(
    *,
    asset_class: str = "",
    category: str = "",
    provider: str = "",
    byok: str = "",
) -> list[dict[str, Any]]:
    ac_filter = asset_class.strip().lower()
    cat_filter = category.strip().upper()
    prov_filter = provider.strip().lower()
    byok_filter = byok.strip().lower()

    out: list[dict[str, Any]] = []
    for raw in UNIFIED_DATASETS:
        if ac_filter and ac_filter != "all" and raw["asset_class"].lower() != ac_filter:
            continue
        if cat_filter and cat_filter != "ALL" and raw["category"].upper() != cat_filter:
            continue
        if prov_filter and prov_filter != "all" and raw["provider"].lower() != prov_filter:
            continue
        if byok_filter in {"true", "1", "yes"} and not raw["byok_required"]:
            continue
        if byok_filter in {"false", "0", "no"} and raw["byok_required"]:
            continue
        out.append(serialize_dataset(raw))
    return out


def get_dataset_entry(dataset_id: str) -> dict[str, Any] | None:
    for raw in UNIFIED_DATASETS:
        if raw["id"] == dataset_id:
            return serialize_dataset(raw)
    return None


def search_symbols(*, q: str = "", asset_class: str = "") -> list[dict[str, Any]]:
    needle = q.strip().upper()
    ac = asset_class.strip().lower()
    matches: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for raw in UNIFIED_DATASETS:
        if (
            ac
            and ac != "all"
            and raw["asset_class"].lower() != ac
            and raw["category"].lower() != ac
        ):
            continue
        for sym in raw["symbols"]:
            if needle and needle not in sym.upper() and needle not in raw["name"].upper():
                continue
            key = (sym, raw["id"])
            if key in seen:
                continue
            seen.add(key)
            matches.append(
                {
                    "symbol": sym,
                    "dataset_id": raw["id"],
                    "dataset_name": raw["name"],
                    "asset_class": raw["asset_class"],
                    "category": raw["category"],
                    "provider": raw["provider"],
                    "byok_required": bool(raw["byok_required"]),
                }
            )
    return matches[:40]


def build_futures_metrics(symbol: str, *, bars: list[dict[str, Any]]) -> dict[str, Any]:
    digest = hashlib.sha256(symbol.strip().upper().encode("utf-8")).digest()
    base_oi = Decimal("245000000") + Decimal(digest[0] * 1200000)
    series: list[dict[str, Any]] = []
    sample = bars[-24:] if bars else []
    for idx, bar in enumerate(sample):
        fr = Decimal("0.0085") + Decimal((digest[idx % 32] % 17) - 6) * Decimal("0.0012")
        oi = base_oi + Decimal(idx * 850000)
        series.append(
            {
                "timestamp": int(bar["timestamp"]),
                "funding_rate_pct": _jnum(fr, places=_Q4),
                "open_interest": _jnum(oi, places=_Q2),
            }
        )
    latest_fr = series[-1]["funding_rate_pct"] if series else 0.01
    latest_oi = series[-1]["open_interest"] if series else 245000000.0
    basis_bps = _jnum(Decimal("12.4") + Decimal(digest[1] % 18) * Decimal("0.7"), places=_Q2)
    return {
        "funding_rate_pct": latest_fr,
        "open_interest": latest_oi,
        "basis_bps": basis_bps,
        "series": series,
    }


def build_fundamentals_snapshot(symbol: str) -> dict[str, str | float]:
    sym = symbol.strip().upper().replace(".NS", "")
    presets: dict[str, dict[str, str | float]] = {
        "AAPL": {
            "symbol": "AAPL",
            "sector": "Consumer Technology",
            "market_cap": "$3.58T",
            "pe_ratio": 34.2,
            "eps": 6.84,
            "roe_pct": 147.9,
            "dividend_yield_pct": 0.44,
            "next_earnings_date": "2026-01-29",
        },
        "NVDA": {
            "symbol": "NVDA",
            "sector": "Semiconductors",
            "market_cap": "$3.42T",
            "pe_ratio": 49.8,
            "eps": 2.86,
            "roe_pct": 115.4,
            "dividend_yield_pct": 0.03,
            "next_earnings_date": "2026-02-26",
        },
        "RELIANCE": {
            "symbol": "RELIANCE.NS",
            "sector": "Energy & Telecom",
            "market_cap": "INR 20.1L Cr",
            "pe_ratio": 28.4,
            "eps": 104.2,
            "roe_pct": 9.8,
            "dividend_yield_pct": 0.34,
            "next_earnings_date": "2026-01-18",
        },
        "TCS": {
            "symbol": "TCS.NS",
            "sector": "IT Services",
            "market_cap": "INR 14.9L Cr",
            "pe_ratio": 30.1,
            "eps": 136.8,
            "roe_pct": 51.2,
            "dividend_yield_pct": 1.38,
            "next_earnings_date": "2026-01-11",
        },
    }
    if sym in presets:
        return presets[sym]
    digest = hashlib.sha256(sym.encode("utf-8")).digest()
    pe = _jnum(Decimal("18") + Decimal(digest[0] % 28), places=_Q2)
    eps = _jnum(Decimal("2.5") + Decimal(digest[1] % 60) * Decimal("0.35"), places=_Q2)
    roe = _jnum(Decimal("12") + Decimal(digest[2] % 35), places=_Q2)
    return {
        "symbol": symbol.strip().upper(),
        "sector": "Multi-Asset Equity",
        "market_cap": f"${120 + (digest[3] % 480)}B",
        "pe_ratio": pe,
        "eps": eps,
        "roe_pct": roe,
        "dividend_yield_pct": 1.15,
        "next_earnings_date": (datetime.now(UTC)).date().isoformat(),
    }


def build_alternative_sentiment(symbol: str) -> dict[str, Any]:
    sym = symbol.strip().upper()
    digest = hashlib.sha256(sym.encode("utf-8")).digest()
    score_dec = Decimal("0.42") + Decimal((digest[0] % 40) - 15) * Decimal("0.015")
    regime = (
        "RISK-ON BULLISH"
        if score_dec >= Decimal("0.55")
        else ("RISK-OFF DEFENSIVE" if score_dec <= Decimal("0.35") else "NEUTRAL MACRO")
    )
    return {
        "score": _jnum(score_dec, places=_Q2),
        "regime": regime,
        "headlines": [
            {
                "title": f"Institutional order-flow accumulation accelerates in {sym}",
                "sentiment": "POSITIVE",
                "score": 0.78,
            },
            {
                "title": f"Implied term structure steepens ahead of macro liquidity window ({sym})",
                "sentiment": "NEUTRAL",
                "score": 0.52,
            },
            {
                "title": f"Cross-venue funding basis compresses toward 30d median for {sym}",
                "sentiment": "POSITIVE",
                "score": 0.64,
            },
        ],
    }

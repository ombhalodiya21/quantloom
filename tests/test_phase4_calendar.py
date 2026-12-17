"""Phase 4 tests: pure deterministic MarketCalendar and FeedRouter market-hours hook."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
import pytest

from core.calendar import Market, MarketCalendar
from core.config import Settings
from core.contracts import AssetClass, OHLCVBar
from core.feed_router import FeedRouter
from core.providers.base import BaseFeedProvider
from core.registry import InstrumentRegistry
from core.storage import MarketStore


def _ist(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=ZoneInfo("Asia/Kolkata"))


def _et(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=ZoneInfo("America/New_York"))


def test_calendar_uses_builtin_zoneinfo_and_declares_tzdata() -> None:
    root = Path(__file__).resolve().parents[1]
    source = (root / "core" / "calendar.py").read_text(encoding="utf-8")
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")

    assert "from zoneinfo import" in source
    assert "pytz" not in source
    assert "tzdata>=2024.1" in pyproject

    calendar = MarketCalendar()
    assert isinstance(calendar.timezone("NSE"), ZoneInfo)
    assert calendar.timezone("NSE").key == "Asia/Kolkata"
    assert calendar.timezone(Market.NYSE).key == "America/New_York"


def test_calendar_resolves_registry_instruments_to_markets() -> None:
    calendar = MarketCalendar()
    registry = InstrumentRegistry()
    expected = {
        "NSE:RELIANCE": Market.NSE,
        "NFO:NIFTY": Market.NFO,
        "IDX:SPX": Market.NYSE,
        "IDX:DAX": Market.XETRA,
        "IDX:N225": Market.TSE,
        "IDX:HSI": Market.HKEX,
        "IDX:INDIAVIX": Market.NSE,
        "COMEX:GC": Market.COMEX,
        "MCX:GOLD": Market.MCX,
        "FX:USDINR": Market.FOREX,
        "US:NVDA": Market.NYSE,
        "CRYPTO:BTCUSDT": Market.CRYPTO,
    }
    for canonical_id, market in expected.items():
        instrument = registry.get(canonical_id)
        assert instrument is not None
        assert calendar.market_for_instrument(instrument) is market

    assert calendar.resolve_market(AssetClass.US_EQUITY) is Market.NYSE
    assert calendar.resolve_market("us_equity") is Market.NYSE
    assert calendar.resolve_market("FX") is Market.FOREX
    assert calendar.resolve_market("NSE:RELIANCE") is Market.NSE
    with pytest.raises(ValueError):
        calendar.resolve_market("UNKNOWN_EXCHANGE")


def test_nse_hours_midnight_weekend_and_holiday_rules() -> None:
    calendar = MarketCalendar()

    # 09:15 IST open inclusive; 15:30 IST close exclusive.
    assert calendar.is_market_open("NSE", _ist(2026, 12, 17, 9, 15)) is True
    assert calendar.is_market_open("NSE", _ist(2026, 12, 17, 9, 14)) is False
    assert calendar.is_market_open("NSE", _ist(2026, 12, 17, 15, 29)) is True
    assert calendar.is_market_open("NSE", _ist(2026, 12, 17, 15, 30)) is False

    # Midnight in India is closed.
    midnight_ist = _ist(2026, 12, 18, 0, 0)
    assert calendar.is_open("NSE", midnight_ist) is False
    assert calendar.is_market_open(
        "NSE", datetime(2026, 12, 17, 18, 30, tzinfo=UTC)
    ) is False

    # Weekend closed.
    assert calendar.is_trading_day("NSE", date(2026, 12, 20)) is False  # Sunday
    assert calendar.is_market_open("NSE", _ist(2026, 12, 20, 11, 0)) is False

    # Republic Day 2026 (Monday) and Christmas 2026 (Friday) are holidays.
    republic_day = _ist(2026, 1, 26, 10, 0)
    assert calendar.is_holiday("NSE", date(2026, 1, 26)) is True
    assert calendar.is_trading_day("NSE", date(2026, 1, 26)) is False
    assert calendar.is_market_open("NSE", republic_day) is False
    assert calendar.is_holiday("NSE", date(2026, 12, 25)) is True

    status = calendar.market_status("NSE", republic_day)
    assert status.is_open is False
    assert status.reason == "holiday"
    assert status.status == "closed"

    saturday_status = calendar.market_status("NSE", _ist(2026, 12, 19, 12, 0))
    assert saturday_status.reason == "weekend"

    open_status = calendar.market_status("NSE", _ist(2026, 12, 17, 11, 0))
    assert open_status.is_open is True
    assert open_status.reason == "open"
    assert open_status.next_open > open_status.local_time


def test_us_hours_sunday_and_dst_aware_open_close() -> None:
    calendar = MarketCalendar()

    # Sunday closed.
    sunday = _et(2026, 12, 20, 11, 0)
    assert calendar.is_trading_day("NYSE", date(2026, 12, 20)) is False
    assert calendar.is_market_open("NYSE", sunday) is False
    status = calendar.market_status("NYSE", sunday)
    assert status.reason == "weekend"
    assert status.next_open is not None
    assert status.next_open.weekday() == 0  # Monday open

    # Winter (EST, UTC-5): 09:30 ET == 14:30 UTC.
    assert calendar.is_market_open(
        "NYSE", datetime(2026, 1, 15, 14, 30, tzinfo=UTC)
    ) is True
    assert calendar.is_market_open(
        "NYSE", datetime(2026, 1, 15, 14, 29, tzinfo=UTC)
    ) is False
    assert calendar.is_market_open(
        "NYSE", datetime(2026, 1, 15, 21, 0, tzinfo=UTC)
    ) is False  # 16:00 ET close

    # Summer (EDT, UTC-4): 09:30 ET == 13:30 UTC.
    assert calendar.is_market_open(
        "NYSE", datetime(2026, 7, 15, 13, 30, tzinfo=UTC)
    ) is True
    assert calendar.is_market_open(
        "NYSE", datetime(2026, 7, 15, 13, 29, tzinfo=UTC)
    ) is False

    # Thanksgiving 2026 (4th Thursday Nov) and observed Independence Day (Fri Jul 3).
    assert calendar.is_holiday("NYSE", date(2026, 11, 26)) is True
    assert calendar.is_market_open("NYSE", _et(2026, 11, 26, 11, 0)) is False
    assert calendar.is_holiday("NYSE", date(2026, 7, 3)) is True
    assert calendar.is_trading_day("NYSE", date(2026, 7, 6)) is True


def test_crypto_forex_and_trading_day_helpers() -> None:
    calendar = MarketCalendar()

    # Crypto trades 24/7, including Sunday midnight UTC.
    assert calendar.is_trading_day("CRYPTO", date(2026, 12, 20)) is True
    assert calendar.is_market_open(
        "CRYPTO", datetime(2026, 12, 20, 0, 0, tzinfo=UTC)
    ) is True
    crypto_status = calendar.market_status(
        "CRYPTO", datetime(2026, 12, 20, 0, 0, tzinfo=UTC)
    )
    assert crypto_status.reason == "always_open"
    assert crypto_status.next_close is None

    # FX is closed on weekends and open on weekdays.
    assert calendar.is_market_open(
        "FOREX", datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    ) is False
    assert calendar.is_market_open(
        "FOREX", datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    ) is True

    # Next open after Friday close skips the weekend.
    after_friday_close = _ist(2026, 12, 18, 16, 0)
    nxt = calendar.next_open("NSE", after_friday_close)
    assert nxt == _ist(2026, 12, 21, 9, 15)

    # Before open returns same-day open.
    assert calendar.next_open("NSE", _ist(2026, 12, 17, 8, 0)) == _ist(
        2026, 12, 17, 9, 15
    )

    # Trading-day helpers skip weekends and Republic Day (Mon 2026-01-26).
    assert calendar.next_trading_day("NSE", date(2026, 1, 23)) == date(2026, 1, 27)
    assert calendar.previous_trading_day("NSE", date(2026, 1, 27)) == date(
        2026, 1, 23
    )
    assert calendar.trading_days("NSE", date(2026, 12, 14), date(2026, 12, 18)) == [
        date(2026, 12, 14),
        date(2026, 12, 15),
        date(2026, 12, 16),
        date(2026, 12, 17),
        date(2026, 12, 18),
    ]
    assert calendar.trading_days("NSE", date(2026, 12, 18), date(2026, 12, 14)) == []


def test_custom_holiday_overrides_merge_with_catalog() -> None:
    calendar = MarketCalendar(holidays={Market.NSE: [date(2026, 12, 17)]})
    assert calendar.is_holiday("NSE", date(2026, 12, 17)) is True
    assert calendar.is_market_open("NSE", _ist(2026, 12, 17, 11, 0)) is False
    # Built-in holidays remain present.
    assert calendar.is_holiday("NSE", date(2026, 12, 25)) is True


def test_market_session_bounds_are_timezone_aware() -> None:
    calendar = MarketCalendar()
    session = calendar.session("NSE", date(2026, 12, 17))
    assert session is not None
    assert session.opens_at == _ist(2026, 12, 17, 9, 15)
    assert session.closes_at == _ist(2026, 12, 17, 15, 30)
    assert session.open_utc == datetime(2026, 12, 17, 3, 45, tzinfo=UTC)
    assert session.close_utc == datetime(2026, 12, 17, 10, 0, tzinfo=UTC)
    assert session.duration == timedelta(hours=6, minutes=15)
    assert calendar.session("NSE", date(2026, 12, 19)) is None


# ---------------------------------------------------------------------------
# FeedRouter market-hours hook
# ---------------------------------------------------------------------------


def _settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


def _bar(
    canonical_id: str,
    timestamp: datetime,
    *,
    source: str = "cached",
) -> OHLCVBar:
    return OHLCVBar(
        canonical_id=canonical_id,
        timeframe="1d",
        timestamp=timestamp,
        open=99.0,
        high=101.0,
        low=98.0,
        close=100.0,
        volume=1000.0,
        source=source,
    )


class CountingProvider(BaseFeedProvider):
    name = "counting"
    tier = "free"
    freshness = "delayed"

    def __init__(self) -> None:
        self.calls = 0
        self.bar_timestamp = datetime(2026, 12, 17, 10, 0, tzinfo=UTC)

    async def fetch_ohlcv(
        self, instrument: Any, timeframe: str, limit: int = 300
    ) -> list[OHLCVBar]:
        self.calls += 1
        return [
            _bar(
                instrument.canonical_id,
                self.bar_timestamp,
                source=self.name,
            )
        ]

    async def fetch_quote(self, instrument: Any) -> dict[str, Any]:
        return {}


def _seed_stale_bar(
    store: MarketStore,
    canonical_id: str,
    timestamp: datetime,
    ingested_at: datetime,
) -> None:
    store.upsert_bars([_bar(canonical_id, timestamp)])
    with duckdb.connect(str(store.db_path)) as con:
        con.execute(
            "UPDATE ohlcv_bars SET ingested_at = ? "
            "WHERE canonical_id = ? AND timeframe = ?",
            [ingested_at, canonical_id, "1d"],
        )


def test_feed_router_skips_polling_nse_at_midnight(tmp_path: Path) -> None:
    store = MarketStore(_settings(tmp_path))
    midnight = datetime(2026, 12, 17, 18, 30, tzinfo=UTC)  # 00:00 IST
    _seed_stale_bar(
        store,
        "NSE:RELIANCE",
        midnight - timedelta(hours=10),
        midnight - timedelta(hours=2),
    )
    provider = CountingProvider()
    router = FeedRouter(
        store=store,
        registry=InstrumentRegistry(),
        free_providers={AssetClass.INDIA_EQUITY: provider},
        calendar=MarketCalendar(),
        clock=lambda: midnight,
    )

    bars, provenance, warnings = asyncio.run(
        router.get_bars("NSE:RELIANCE", "1d", now=midnight)
    )
    assert provider.calls == 0
    assert len(bars) == 1
    assert provenance.source == "duckdb-cache"
    assert provenance.freshness == "stale"
    assert warnings and "closed" in warnings[0].lower()


def test_feed_router_skips_polling_us_equities_on_sunday(tmp_path: Path) -> None:
    store = MarketStore(_settings(tmp_path))
    sunday = datetime(2026, 12, 20, 15, 0, tzinfo=UTC)  # Sunday 10:00 ET
    _seed_stale_bar(
        store,
        "US:NVDA",
        datetime(2026, 12, 18, 21, 0, tzinfo=UTC),
        sunday - timedelta(hours=3),
    )
    provider = CountingProvider()
    router = FeedRouter(
        store=store,
        registry=InstrumentRegistry(),
        free_providers={AssetClass.US_EQUITY: provider},
        calendar=MarketCalendar(),
        clock=lambda: sunday,
    )

    bars, provenance, warnings = asyncio.run(router.get_bars("US:NVDA", "1d"))
    assert provider.calls == 0
    assert len(bars) == 1
    assert provenance.freshness == "stale"
    assert any("closed" in warning.lower() for warning in warnings)


def test_feed_router_skips_polling_when_closed_without_cache(tmp_path: Path) -> None:
    store = MarketStore(_settings(tmp_path))
    sunday = datetime(2026, 12, 20, 15, 0, tzinfo=UTC)
    provider = CountingProvider()
    router = FeedRouter(
        store=store,
        registry=InstrumentRegistry(),
        free_providers={AssetClass.US_EQUITY: provider},
        calendar=MarketCalendar(),
        clock=lambda: sunday,
    )

    bars, provenance, warnings = asyncio.run(router.get_bars("US:NVDA", "1d"))
    assert provider.calls == 0
    assert bars == []
    assert provenance.source == "duckdb-cache"
    assert provenance.freshness == "stale"
    assert warnings and "closed" in warnings[0].lower()


def test_feed_router_still_fetches_while_market_is_open(tmp_path: Path) -> None:
    store = MarketStore(_settings(tmp_path))
    open_time = datetime(2026, 12, 17, 5, 0, tzinfo=UTC)  # 10:30 IST
    _seed_stale_bar(
        store,
        "NSE:RELIANCE",
        open_time - timedelta(hours=8),
        open_time - timedelta(hours=2),
    )
    provider = CountingProvider()
    provider.bar_timestamp = open_time
    router = FeedRouter(
        store=store,
        registry=InstrumentRegistry(),
        free_providers={AssetClass.INDIA_EQUITY: provider},
        calendar=MarketCalendar(),
        clock=lambda: open_time,
    )

    bars, provenance, warnings = asyncio.run(router.get_bars("NSE:RELIANCE", "1d"))
    assert provider.calls == 1
    assert len(bars) == 1
    assert provenance.source == "counting"
    assert provenance.freshness == "delayed"
    assert warnings == []
    # Refreshed bars are served from cache afterward with no extra poll.
    asyncio.run(router.get_bars("NSE:RELIANCE", "1d"))
    assert provider.calls == 1

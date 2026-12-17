"""Phase 4 tests: pure deterministic MarketCalendar and FeedRouter market-hours hook."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
import pytest
from fastapi.testclient import TestClient

from app import create_app
from core.calendar import Market, MarketCalendar
from core.calendar_master import ContractMaster
from core.calendar_master import MarketCalendar as MasterCalendar
from core.config import Settings
from core.contracts import AssetClass, OHLCVBar
from core.corp_actions import CorporateActionEngine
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
    assert "tzdata>=2024.2" in pyproject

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


# ---------------------------------------------------------------------------
# Phase 4: dynamic contract master, corporate actions, calendar REST API
# ---------------------------------------------------------------------------


def test_master_calendar_holidays_and_trading_days() -> None:
    calendar = MasterCalendar()
    assert calendar.is_trading_day("NSE", date(2026, 1, 26)) is False
    assert calendar.is_trading_day("BSE", date(2026, 5, 28)) is False
    assert calendar.is_trading_day("US_EQUITY", date(2026, 12, 25)) is False
    assert calendar.is_trading_day("NSE", date(2026, 12, 19)) is False  # Saturday
    assert calendar.is_trading_day("NSE", date(2026, 12, 20)) is False  # Sunday
    assert calendar.is_trading_day("NSE", date(2026, 12, 17)) is True
    # Crypto trades every day, including weekends.
    assert calendar.is_trading_day("CRYPTO", date(2026, 12, 20)) is True
    # Test-injected holiday dictionaries are honoured.
    injected = MasterCalendar({"NSE": ["2026-12-17"]})
    assert injected.is_trading_day("NSE", date(2026, 12, 17)) is False
    assert injected.is_trading_day("NSE", date(2026, 12, 18)) is True


def test_nse_tuesday_bse_thursday_expiry_and_holiday_shifts() -> None:
    calendar = MasterCalendar()

    nifty = calendar.get_upcoming_expiries("NFO:NIFTY", date(2026, 2, 24), count=6)
    by_original = {
        (item["shifted_from"] or item["expiry_date"]): item for item in nifty
    }
    assert by_original["2026-02-24"]["cycle"] == "monthly"
    assert by_original["2026-03-10"]["cycle"] == "weekly"
    holi = by_original["2026-03-03"]
    assert holi["expiry_date"] == "2026-03-02"
    assert holi["shifted_from"] == "2026-03-03"
    assert holi["cycle"] == "weekly"
    assert holi["is_expiry_day"] is True
    monthly_march = by_original["2026-03-31"]
    assert monthly_march["expiry_date"] == "2026-03-30"
    assert monthly_march["shifted_from"] == "2026-03-31"
    assert monthly_march["cycle"] == "monthly"

    sensex = calendar.get_upcoming_expiries("NFO:SENSEX", date(2026, 5, 1), count=5)
    sensex_by_original = {
        (item["shifted_from"] or item["expiry_date"]): item for item in sensex
    }
    bakri = sensex_by_original["2026-05-28"]
    assert bakri["expiry_date"] == "2026-05-27"
    assert bakri["shifted_from"] == "2026-05-28"
    assert bakri["cycle"] == "monthly"
    # SENSEX weekly Thursdays remain weekly except the month's last Thursday.
    assert sensex_by_original["2026-05-07"]["cycle"] == "weekly"
    assert sensex_by_original["2026-05-07"]["shifted_from"] is None

    banknifty = calendar.get_upcoming_expiries(
        "NFO:BANKNIFTY", date(2026, 1, 1), count=4
    )
    assert len(banknifty) == 4
    assert all(item["cycle"] == "monthly" for item in banknifty)
    for item in banknifty:
        scheduled = date.fromisoformat(item["shifted_from"] or item["expiry_date"])
        assert scheduled.weekday() == 1  # Tuesday
        assert (scheduled + timedelta(days=7)).month != scheduled.month

    # BSE BANKEX is monthly-only on the last Thursday.
    bankex = calendar.get_upcoming_expiries("NFO:BANKEX", date(2026, 1, 1), count=3)
    assert all(item["cycle"] == "monthly" for item in bankex)
    for item in bankex:
        scheduled = date.fromisoformat(item["shifted_from"] or item["expiry_date"])
        assert scheduled.weekday() == 3  # Thursday
        assert (scheduled + timedelta(days=7)).month != scheduled.month


def test_dynamic_expiry_specific_lot_size_transitions(tmp_path: Path) -> None:
    db_path = tmp_path / "contract_master.duckdb"
    master = ContractMaster(db_path)

    # Verified seeded index defaults are present.
    assert master.get_lot_size("NFO:NIFTY", date(2026, 12, 29)) == 65
    assert master.get_lot_size("NFO:BANKNIFTY") == 30
    assert master.get_lot_size("NFO:FINNIFTY") == 60
    assert master.get_lot_size("NFO:MIDCPNIFTY") == 120
    assert master.get_lot_size("NFO:NIFTYNXT50") == 25
    assert master.get_lot_size("NFO:SENSEX") == 20
    assert master.get_lot_size("NFO:BANKEX") == 30
    assert master.get_lot_size("NSE:UNKNOWN_SYMBOL") == 1

    saved = master.upsert_lot_schedule(
        [
            {
                "canonical_id": "NSE:HDFCBANK",
                "expiry_date": "2026-12-29",
                "lot_size": 650,
            },
            {
                "canonical_id": "NSE:HDFCBANK",
                "expiry_date": "2027-01-26",
                "lot_size": 750,
            },
        ]
    )
    assert saved == 2
    assert master.get_lot_size("NSE:HDFCBANK", date(2026, 12, 29)) == 650
    assert master.get_lot_size("NSE:HDFCBANK", date(2027, 1, 26)) == 750
    # Unknown expiry falls back to the latest known lot size for the symbol.
    assert master.get_lot_size("NSE:HDFCBANK", date(2027, 2, 23)) == 750
    assert master.get_lot_size("NSE:HDFCBANK") == 750

    # Re-opening the same DuckDB file preserves the schedule without reseeding.
    reloaded = ContractMaster(db_path)
    assert reloaded.get_lot_size("NSE:HDFCBANK", date(2026, 12, 29)) == 650
    assert reloaded.get_lot_size("NSE:HDFCBANK", date(2027, 1, 26)) == 750


def test_us_equity_dst_and_crypto_sunday_market_hours() -> None:
    calendar = MasterCalendar()

    # Winter EST (UTC-5): 09:30 ET == 14:30 UTC, 16:00 ET == 21:00 UTC.
    winter_open = calendar.is_market_open(
        AssetClass.US_EQUITY, datetime(2026, 1, 15, 14, 30, tzinfo=UTC)
    )
    assert winter_open["is_open"] is True
    assert winter_open["session"] == "regular"
    assert winter_open["exchange_tz"] == "America/New_York"
    assert winter_open["local_time"].startswith("2026-01-15T09:30:00")
    assert "-05:00" in winter_open["local_time"]
    assert calendar.is_market_open(
        AssetClass.US_EQUITY, datetime(2026, 1, 15, 14, 29, tzinfo=UTC)
    )["is_open"] is False
    assert calendar.is_market_open(
        AssetClass.US_EQUITY, datetime(2026, 1, 15, 20, 59, tzinfo=UTC)
    )["is_open"] is True
    assert calendar.is_market_open(
        AssetClass.US_EQUITY, datetime(2026, 1, 15, 21, 0, tzinfo=UTC)
    )["is_open"] is False

    # Summer EDT (UTC-4): 09:30 ET == 13:30 UTC, 16:00 ET == 20:00 UTC.
    summer_open = calendar.is_market_open(
        AssetClass.US_EQUITY, datetime(2026, 7, 15, 13, 30, tzinfo=UTC)
    )
    assert summer_open["is_open"] is True
    assert summer_open["session"] == "regular"
    assert "-04:00" in summer_open["local_time"]
    assert calendar.is_market_open(
        AssetClass.US_EQUITY, datetime(2026, 7, 15, 13, 29, tzinfo=UTC)
    )["is_open"] is False
    assert calendar.is_market_open(
        AssetClass.US_EQUITY, datetime(2026, 7, 15, 19, 59, tzinfo=UTC)
    )["is_open"] is True
    assert calendar.is_market_open(
        AssetClass.US_EQUITY, datetime(2026, 7, 15, 20, 0, tzinfo=UTC)
    )["is_open"] is False

    # India pre-open / regular / closed boundaries in IST.
    pre_open = calendar.is_market_open(
        AssetClass.INDIA_EQUITY,
        datetime(2026, 12, 17, 3, 35, tzinfo=UTC),  # 09:05 IST
    )
    assert pre_open["is_open"] is True
    assert pre_open["session"] == "pre_open"
    assert pre_open["exchange_tz"] == "Asia/Kolkata"
    regular = calendar.is_market_open(
        AssetClass.INDIA_FNO,
        datetime(2026, 12, 17, 4, 0, tzinfo=UTC),  # 09:30 IST
    )
    assert regular["is_open"] is True
    assert regular["session"] == "regular"
    closed = calendar.is_market_open(
        AssetClass.INDIA_EQUITY,
        datetime(2026, 12, 17, 10, 0, tzinfo=UTC),  # 15:30 IST
    )
    assert closed["is_open"] is False
    assert closed["session"] == "closed"

    # Crypto is always open, including Sunday.
    crypto = calendar.is_market_open(
        AssetClass.CRYPTO, datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    )
    assert crypto == {
        "is_open": True,
        "session": "regular",
        "exchange_tz": "UTC",
        "local_time": "2026-12-20T12:00:00+00:00",
    }

    # FOREX/COMMODITY/GLOBAL_INDEX are closed on weekends, open on weekdays.
    for asset_class in (
        AssetClass.FOREX,
        AssetClass.COMMODITY,
        AssetClass.GLOBAL_INDEX,
    ):
        assert calendar.is_market_open(
            asset_class, datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        )["is_open"] is False
        assert calendar.is_market_open(
            asset_class, datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        )["is_open"] is True


def test_split_and_bonus_backward_adjustment_continuity() -> None:
    bars = [
        {
            "canonical_id": "NSE:RELIANCE",
            "timeframe": "1d",
            "timestamp": "2026-06-14T00:00:00Z",
            "open": 100.0,
            "high": 104.0,
            "low": 98.0,
            "close": 102.0,
            "volume": 1000.0,
        },
        {
            "canonical_id": "NSE:RELIANCE",
            "timeframe": "1d",
            "timestamp": "2026-06-15T00:00:00Z",
            "open": 51.0,
            "high": 52.0,
            "low": 49.0,
            "close": 50.0,
            "volume": 2000.0,
        },
        {
            "canonical_id": "NSE:RELIANCE",
            "timeframe": "1d",
            "timestamp": "2026-06-16T00:00:00Z",
            "open": 50.0,
            "high": 53.0,
            "low": 48.0,
            "close": 52.0,
            "volume": 1500.0,
        },
    ]
    actions = [
        {
            "canonical_id": "NSE:RELIANCE",
            "ex_date": "2026-06-15",
            "action_type": "split",
            "ratio": 2.0,
        }
    ]
    adjusted = CorporateActionEngine.adjust_bars(bars, actions)

    # Inputs are never mutated.
    assert bars[0]["open"] == 100.0
    assert bars[0]["volume"] == 1000.0
    assert adjusted is not bars
    assert adjusted[0] is not bars[0]

    # Bars strictly before ex-date: OHLC halved, volume doubled.
    assert adjusted[0]["open"] == 50.0
    assert adjusted[0]["high"] == 52.0
    assert adjusted[0]["low"] == 49.0
    assert adjusted[0]["close"] == 51.0
    assert adjusted[0]["volume"] == 2000.0

    # Bars on/after ex-date remain unchanged.
    assert adjusted[1]["open"] == 51.0
    assert adjusted[1]["close"] == 50.0
    assert adjusted[1]["volume"] == 2000.0
    assert adjusted[2]["open"] == 50.0
    assert adjusted[2]["close"] == 52.0
    assert adjusted[2]["volume"] == 1500.0

    # 1:1 bonus uses the same ratio convention and rounds to 4 decimals.
    bonus_actions = [
        {
            "canonical_id": "NSE:RELIANCE",
            "ex_date": "2026-06-15",
            "action_type": "bonus",
            "ratio": 2.0,
        }
    ]
    bonus_adjusted = CorporateActionEngine.adjust_bars(bars, bonus_actions)
    assert bonus_adjusted[0]["close"] == 51.0
    assert bonus_adjusted[0]["volume"] == 2000.0
    # Dividends do not alter price/volume continuity.
    dividend_actions = [
        {
            "canonical_id": "NSE:RELIANCE",
            "ex_date": "2026-06-15",
            "action_type": "dividend",
            "ratio": 2.0,
            "cash_amount": 5.0,
        }
    ]
    dividend_adjusted = CorporateActionEngine.adjust_bars(bars, dividend_actions)
    assert dividend_adjusted[0]["close"] == 102.0
    assert dividend_adjusted[0]["volume"] == 1000.0

    rounding_bars = [
        {
            "timestamp": "2026-06-14T00:00:00Z",
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 100.0,
        }
    ]
    rounded = CorporateActionEngine.adjust_bars(
        rounding_bars,
        [
            {
                "ex_date": date(2026, 6, 15),
                "action_type": "split",
                "ratio": 3.0,
            }
        ],
    )
    assert rounded[0]["close"] == 33.3333
    assert rounded[0]["volume"] == 300.0


def test_corporate_actions_persist_and_feed_router_adjusts(
    tmp_path: Path,
) -> None:
    store = MarketStore(_settings(tmp_path))
    engine = CorporateActionEngine(store)
    assert engine.upsert_action(
        {
            "canonical_id": "NSE:RELIANCE",
            "ex_date": "2026-06-15",
            "action_type": "split",
            "ratio": 2.0,
        }
    ) == 1
    stored = engine.get_actions("NSE:RELIANCE")
    assert len(stored) == 1
    assert stored[0]["ex_date"] == "2026-06-15"
    assert stored[0]["ratio"] == 2.0

    store.upsert_bars(
        [
            _bar("NSE:RELIANCE", datetime(2026, 6, 14, 10, 0, tzinfo=UTC)),
            OHLCVBar(
                canonical_id="NSE:RELIANCE",
                timeframe="1d",
                timestamp=datetime(2026, 6, 15, 10, 0, tzinfo=UTC),
                open=50.0,
                high=52.0,
                low=49.0,
                close=51.0,
                volume=2000.0,
            ),
        ]
    )
    router = FeedRouter(
        store=store,
        registry=InstrumentRegistry(),
        calendar=MarketCalendar(),
        corp_actions=engine,
        respect_market_hours=False,
    )
    raw_bars, _, _ = asyncio.run(router.get_bars("NSE:RELIANCE", "1d"))
    assert raw_bars[0]["close"] == 100.0
    adjusted_bars, _, _ = asyncio.run(
        router.get_bars("NSE:RELIANCE", "1d", adjusted=True)
    )
    assert adjusted_bars[0]["close"] == 50.0
    assert adjusted_bars[0]["volume"] == 2000.0
    assert adjusted_bars[1]["close"] == 51.0
    # Raw DuckDB bars remain untouched.
    raw_again, _, _ = asyncio.run(router.get_bars("NSE:RELIANCE", "1d"))
    assert raw_again[0]["close"] == 100.0


def test_calendar_rest_endpoints_return_contract_envelopes(
    tmp_path: Path,
) -> None:
    application = create_app(_settings(tmp_path))
    with TestClient(application) as client:
        status_response = client.get("/api/calendar/status")
        assert status_response.status_code == 200
        status_body = status_response.json()
        assert set(status_body) == {"data", "provenance", "warnings"}
        assert set(status_body["data"]) == {
            asset_class.value for asset_class in AssetClass
        }
        for item in status_body["data"].values():
            assert set(item) == {
                "is_open",
                "session",
                "exchange_tz",
                "local_time",
            }
            assert isinstance(item["is_open"], bool)
            assert item["session"] in {"regular", "pre_open", "closed"}

        expiries_response = client.get(
            "/api/calendar/expiries",
            params={
                "underlying": "NFO:NIFTY",
                "count": 4,
                "from_date": "2026-03-01",
            },
        )
        assert expiries_response.status_code == 200
        expiries_body = expiries_response.json()
        assert set(expiries_body) == {"data", "provenance", "warnings"}
        assert len(expiries_body["data"]) == 4
        for item in expiries_body["data"]:
            assert set(item) == {
                "expiry_date",
                "cycle",
                "is_expiry_day",
                "shifted_from",
                "lot_size",
            }
            assert item["lot_size"] == 65
        holi = next(
            item
            for item in expiries_body["data"]
            if item["shifted_from"] == "2026-03-03"
        )
        assert holi["expiry_date"] == "2026-03-02"
        assert holi["cycle"] == "weekly"

        # Dynamic expiry-specific lot transition is returned by the API.
        application.state.contract_master.upsert_lot_schedule(
            [
                {
                    "canonical_id": "NSE:HDFCBANK",
                    "expiry_date": "2026-12-29",
                    "lot_size": 650,
                },
                {
                    "canonical_id": "NSE:HDFCBANK",
                    "expiry_date": "2027-01-26",
                    "lot_size": 750,
                },
            ]
        )
        dec_lot = client.get(
            "/api/calendar/contract-lot",
            params={
                "canonical_id": "NSE:HDFCBANK",
                "expiry_date": "2026-12-29",
            },
        )
        assert dec_lot.status_code == 200
        dec_body = dec_lot.json()
        assert set(dec_body) == {"data", "provenance", "warnings"}
        assert dec_body["data"]["lot_size"] == 650
        jan_lot = client.get(
            "/api/calendar/contract-lot",
            params={
                "canonical_id": "NSE:HDFCBANK",
                "expiry_date": "2027-01-26",
            },
        )
        assert jan_lot.status_code == 200
        assert jan_lot.json()["data"]["lot_size"] == 750

        default_lot = client.get(
            "/api/calendar/contract-lot",
            params={
                "canonical_id": "NFO:NIFTY",
                "expiry_date": "2026-12-29",
            },
        )
        assert default_lot.status_code == 200
        assert default_lot.json()["data"]["lot_size"] == 65

        bad_count = client.get(
            "/api/calendar/expiries",
            params={"underlying": "NFO:NIFTY", "count": 0},
        )
        assert bad_count.status_code == 422
        assert set(bad_count.json()) == {"error"}

"""Pure, deterministic market calendar for QuantLoom v2.0.

The calendar is intentionally offline and side-effect free: every query takes
explicit dates/timestamps and returns immutable values. Timezone handling uses
Python's built-in :mod:`zoneinfo` only; on Windows the ``tzdata`` package
supplies the IANA database and is declared as a project dependency.

Consumers:
- Phase 3 ``FeedRouter`` uses :meth:`MarketCalendar.is_market_open` to avoid
  polling exchanges while their markets are closed.
- Later phases (F&O lot sizing, expiry-day ELM warnings, split-adjusted
  backtests) use the holiday/session/trading-day helpers.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core.contracts import AssetClass, Instrument


class Market(StrEnum):
    """Supported trading venues/exchange calendars."""

    NSE = "NSE"
    BSE = "BSE"
    NFO = "NFO"
    MCX = "MCX"
    NYSE = "NYSE"
    NASDAQ = "NASDAQ"
    COMEX = "COMEX"
    XETRA = "XETRA"
    TSE = "TSE"
    HKEX = "HKEX"
    FOREX = "FOREX"
    CRYPTO = "CRYPTO"


HolidayInput = Mapping[str | Market | AssetClass | Instrument, Iterable[date]]


@dataclass(frozen=True, slots=True)
class MarketSession:
    """One continuous trading session in the market's local timezone."""

    market: Market
    trading_date: date
    opens_at: datetime
    closes_at: datetime

    @property
    def open_utc(self) -> datetime:
        """Session open normalized to UTC."""
        return self.opens_at.astimezone(UTC)

    @property
    def close_utc(self) -> datetime:
        """Session close normalized to UTC."""
        return self.closes_at.astimezone(UTC)

    @property
    def duration(self) -> timedelta:
        """Total session length."""
        return self.closes_at - self.opens_at


@dataclass(frozen=True, slots=True)
class MarketStatus:
    """Point-in-time market status snapshot."""

    market: Market
    is_open: bool
    reason: str
    local_time: datetime
    timestamp_utc: datetime
    next_open: datetime | None
    next_close: datetime | None

    @property
    def status(self) -> str:
        """Human-readable ``open``/``closed`` state."""
        return "open" if self.is_open else "closed"


@dataclass(frozen=True, slots=True)
class _MarketSpec:
    timezone_name: str
    sessions: tuple[tuple[time, time], ...]
    weekdays: frozenset[int]
    holiday_family: str | None
    always_open: bool = False


_WEEKDAYS = frozenset(range(5))  # Monday-Friday
_ALL_DAYS = frozenset(range(7))

_MARKET_SPECS: dict[Market, _MarketSpec] = {
    Market.NSE: _MarketSpec(
        "Asia/Kolkata",
        ((time(9, 15), time(15, 30)),),
        _WEEKDAYS,
        "IN",
    ),
    Market.BSE: _MarketSpec(
        "Asia/Kolkata",
        ((time(9, 15), time(15, 30)),),
        _WEEKDAYS,
        "IN",
    ),
    Market.NFO: _MarketSpec(
        "Asia/Kolkata",
        ((time(9, 15), time(15, 30)),),
        _WEEKDAYS,
        "IN",
    ),
    Market.MCX: _MarketSpec(
        "Asia/Kolkata",
        ((time(9, 0), time(23, 30)),),
        _WEEKDAYS,
        "IN",
    ),
    Market.NYSE: _MarketSpec(
        "America/New_York",
        ((time(9, 30), time(16, 0)),),
        _WEEKDAYS,
        "US",
    ),
    Market.NASDAQ: _MarketSpec(
        "America/New_York",
        ((time(9, 30), time(16, 0)),),
        _WEEKDAYS,
        "US",
    ),
    Market.COMEX: _MarketSpec(
        "America/New_York",
        ((time(9, 30), time(16, 0)),),
        _WEEKDAYS,
        "US",
    ),
    Market.XETRA: _MarketSpec(
        "Europe/Berlin",
        ((time(9, 0), time(17, 30)),),
        _WEEKDAYS,
        "DE",
    ),
    Market.TSE: _MarketSpec(
        "Asia/Tokyo",
        ((time(9, 0), time(15, 30)),),
        _WEEKDAYS,
        "JP",
    ),
    Market.HKEX: _MarketSpec(
        "Asia/Hong_Kong",
        ((time(9, 30), time(16, 0)),),
        _WEEKDAYS,
        "HK",
    ),
    Market.FOREX: _MarketSpec(
        "UTC",
        ((time(0, 0), time(0, 0)),),  # 24 hours on weekdays
        _WEEKDAYS,
        None,
    ),
    Market.CRYPTO: _MarketSpec(
        "UTC",
        ((time(0, 0), time(0, 0)),),
        _ALL_DAYS,
        None,
        always_open=True,
    ),
}

_MARKET_ALIASES: dict[str, Market] = {
    "NSE": Market.NSE,
    "BSE": Market.BSE,
    "NFO": Market.NFO,
    "MCX": Market.MCX,
    "NYSE": Market.NYSE,
    "US": Market.NYSE,
    "US_EQUITY": Market.NYSE,
    "NASDAQ": Market.NASDAQ,
    "COMEX": Market.COMEX,
    "COMMODITY": Market.COMEX,
    "XETRA": Market.XETRA,
    "DAX": Market.XETRA,
    "TSE": Market.TSE,
    "N225": Market.TSE,
    "TOKYO": Market.TSE,
    "HKEX": Market.HKEX,
    "HSI": Market.HKEX,
    "FOREX": Market.FOREX,
    "FX": Market.FOREX,
    "CRYPTO": Market.CRYPTO,
    "BINANCE": Market.CRYPTO,
    "INDIA_EQUITY": Market.NSE,
    "INDIA_FNO": Market.NFO,
    "GLOBAL_INDEX": Market.NYSE,
}

_TIMEZONE_MARKETS: dict[str, Market] = {
    "Asia/Kolkata": Market.NSE,
    "America/New_York": Market.NYSE,
    "Europe/Berlin": Market.XETRA,
    "Asia/Tokyo": Market.TSE,
    "Asia/Hong_Kong": Market.HKEX,
    "UTC": Market.CRYPTO,
}

_ASSET_CLASS_MARKETS: dict[AssetClass, Market] = {
    AssetClass.INDIA_EQUITY: Market.NSE,
    AssetClass.INDIA_FNO: Market.NFO,
    AssetClass.GLOBAL_INDEX: Market.NYSE,
    AssetClass.COMMODITY: Market.COMEX,
    AssetClass.FOREX: Market.FOREX,
    AssetClass.US_EQUITY: Market.NYSE,
    AssetClass.CRYPTO: Market.CRYPTO,
}

_VENUE_MARKETS: dict[str, Market] = {
    "NSE": Market.NSE,
    "BSE": Market.BSE,
    "NFO": Market.NFO,
    "MCX": Market.MCX,
    "NYSE": Market.NYSE,
    "NASDAQ": Market.NASDAQ,
    "COMEX": Market.COMEX,
    "US": Market.NYSE,
    "FX": Market.FOREX,
    "CRYPTO": Market.CRYPTO,
}

# NSE/BSE equity & F&O trading holidays. NSE does not observe substitute
# weekdays when a listed holiday falls on a weekend, so plain dates suffice.
_INDIA_HOLIDAYS: dict[int, frozenset[date]] = {
    2025: frozenset(
        {
            date(2025, 1, 26),  # Republic Day
            date(2025, 2, 26),  # Maha Shivaratri
            date(2025, 3, 14),  # Holi
            date(2025, 3, 31),  # Id-Ul-Fitr
            date(2025, 4, 10),  # Mahavir Jayanti
            date(2025, 4, 14),  # Dr. Ambedkar Jayanti
            date(2025, 4, 18),  # Good Friday
            date(2025, 5, 1),  # Maharashtra Day
            date(2025, 8, 15),  # Independence Day
            date(2025, 8, 27),  # Ganesh Chaturthi
            date(2025, 9, 5),  # Id-e-Milad
            date(2025, 10, 2),  # Mahatma Gandhi Jayanti / Dussehra
            date(2025, 10, 21),  # Diwali-Balipratipada
            date(2025, 11, 5),  # Prakash Gurpurb
            date(2025, 12, 25),  # Christmas
        }
    ),
    2026: frozenset(
        {
            date(2026, 1, 26),  # Republic Day
            date(2026, 2, 15),  # Maha Shivaratri
            date(2026, 3, 4),  # Holi
            date(2026, 3, 20),  # Id-Ul-Fitr
            date(2026, 3, 26),  # Ram Navami
            date(2026, 3, 31),  # Mahavir Jayanti
            date(2026, 4, 3),  # Good Friday
            date(2026, 4, 14),  # Dr. Ambedkar Jayanti
            date(2026, 5, 1),  # Maharashtra Day / Buddha Purnima
            date(2026, 5, 27),  # Bakri Id
            date(2026, 6, 26),  # Muharram
            date(2026, 8, 15),  # Independence Day
            date(2026, 8, 26),  # Id-e-Milad
            date(2026, 9, 14),  # Ganesh Chaturthi
            date(2026, 10, 2),  # Mahatma Gandhi Jayanti
            date(2026, 10, 20),  # Dussehra
            date(2026, 11, 8),  # Diwali-Laxmi Pujan
            date(2026, 11, 9),  # Diwali-Balipratipada
            date(2026, 11, 24),  # Prakash Gurpurb
            date(2026, 12, 25),  # Christmas
        }
    ),
}

_INDIA_FIXED_HOLIDAYS: tuple[tuple[int, int], ...] = (
    (1, 26),  # Republic Day
    (4, 14),  # Dr. Ambedkar Jayanti
    (5, 1),  # Maharashtra Day
    (8, 15),  # Independence Day
    (10, 2),  # Mahatma Gandhi Jayanti
    (12, 25),  # Christmas
)


def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (nth - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        last = date(year, 12, 31)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - timedelta(days=offset)


def _easter_sunday(year: int) -> date:
    """Anonymous Gregorian computus for Easter Sunday."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month = (h + ell - 7 * m + 114) // 31
    day = ((h + ell - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _us_observed(day: date) -> date:
    if day.weekday() == 5:  # Saturday -> Friday
        return day - timedelta(days=1)
    if day.weekday() == 6:  # Sunday -> Monday
        return day + timedelta(days=1)
    return day


def _us_holidays(year: int) -> frozenset[date]:
    holidays: set[date] = set()

    new_year = date(year, 1, 1)
    if new_year.weekday() == 6:
        holidays.add(date(year, 1, 2))
    elif new_year.weekday() != 5:
        # NYSE does not observe New Year's Day on the prior Friday.
        holidays.add(new_year)

    holidays.add(_nth_weekday(year, 1, 0, 3))  # Martin Luther King Jr. Day
    holidays.add(_nth_weekday(year, 2, 0, 3))  # Washington's Birthday
    holidays.add(_easter_sunday(year) - timedelta(days=2))  # Good Friday
    holidays.add(_last_weekday(year, 5, 0))  # Memorial Day
    holidays.add(_us_observed(date(year, 6, 19)))  # Juneteenth
    holidays.add(_us_observed(date(year, 7, 4)))  # Independence Day
    holidays.add(_nth_weekday(year, 9, 0, 1))  # Labor Day
    holidays.add(_nth_weekday(year, 11, 3, 4))  # Thanksgiving
    holidays.add(_us_observed(date(year, 12, 25)))  # Christmas
    return frozenset(holidays)


def _fixed_holidays(family: str, year: int) -> frozenset[date]:
    if family == "US":
        return _us_holidays(year)
    if family == "IN":
        known = _INDIA_HOLIDAYS.get(year, frozenset())
        fixed = {date(year, month, day) for month, day in _INDIA_FIXED_HOLIDAYS}
        return known | fixed
    return frozenset()


def _coerce_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class MarketCalendar:
    """Deterministic exchange calendar with IANA timezone support."""

    def __init__(self, holidays: HolidayInput | None = None) -> None:
        self._extra_holidays: dict[Market, frozenset[date]] = {}
        for key, values in (holidays or {}).items():
            market = self.resolve_market(key)
            self._extra_holidays[market] = self._extra_holidays.get(
                market, frozenset()
            ) | frozenset(values)

    # ------------------------------------------------------------------
    # Market resolution and metadata
    # ------------------------------------------------------------------

    @staticmethod
    def list_markets() -> tuple[Market, ...]:
        """Return every supported market code."""
        return tuple(Market)

    def resolve_market(
        self, market: str | Market | AssetClass | Instrument
    ) -> Market:
        """Resolve a market code, alias, asset class, or instrument to a market."""
        if isinstance(market, Market):
            return market
        if isinstance(market, Instrument):
            return self.market_for_instrument(market)
        if isinstance(market, AssetClass):
            return _ASSET_CLASS_MARKETS[market]
        if isinstance(market, str):
            key = market.strip().upper()
            if key in _MARKET_ALIASES:
                return _MARKET_ALIASES[key]
            if ":" in key:
                prefix, symbol = key.split(":", 1)
                if prefix == "IDX":
                    return self._resolve_idx_symbol(symbol, timezone=None)
                if prefix in _VENUE_MARKETS:
                    return _VENUE_MARKETS[prefix]
            raise ValueError(f"Unknown market: {market!r}")
        raise TypeError(f"Unsupported market reference: {type(market).__name__}")

    @staticmethod
    def _resolve_idx_symbol(symbol: str, timezone: str | None) -> Market:
        symbol_map = {
            "SPX": Market.NYSE,
            "NDX": Market.NYSE,
            "DJI": Market.NYSE,
            "VIX": Market.NYSE,
            "DXY": Market.NYSE,
            "INDIAVIX": Market.NSE,
            "DAX": Market.XETRA,
            "N225": Market.TSE,
            "HSI": Market.HKEX,
        }
        resolved = symbol_map.get(symbol.upper())
        if resolved is not None:
            return resolved
        if timezone is not None:
            return _TIMEZONE_MARKETS.get(timezone, Market.NYSE)
        return Market.NYSE

    def market_for_instrument(self, instrument: Instrument) -> Market:
        """Map a canonical instrument to its exchange calendar."""
        prefix = instrument.canonical_id.split(":", 1)[0].upper()
        if prefix == "IDX":
            symbol = instrument.canonical_id.split(":", 1)[1]
            return self._resolve_idx_symbol(symbol, instrument.timezone)
        if prefix in _VENUE_MARKETS:
            return _VENUE_MARKETS[prefix]
        if instrument.timezone in _TIMEZONE_MARKETS:
            return _TIMEZONE_MARKETS[instrument.timezone]
        return _ASSET_CLASS_MARKETS[instrument.asset_class]

    def timezone(self, market: str | Market | AssetClass | Instrument) -> ZoneInfo:
        """Return the IANA timezone for ``market`` using :mod:`zoneinfo`."""
        resolved = self.resolve_market(market)
        name = _MARKET_SPECS[resolved].timezone_name
        try:
            return ZoneInfo(name)
        except ZoneInfoNotFoundError as exc:  # pragma: no cover - environment guard
            raise RuntimeError(
                f"Timezone data for {name!r} is unavailable. Install the 'tzdata' "
                "package (required on Windows)."
            ) from exc

    def _localize(
        self,
        market: str | Market | AssetClass | Instrument,
        at: datetime,
    ) -> tuple[Market, datetime]:
        resolved = self.resolve_market(market)
        tz = self.timezone(resolved)
        if at.tzinfo is None:
            # Naive inputs are interpreted as market-local wall time.
            return resolved, at.replace(tzinfo=tz)
        return resolved, at.astimezone(tz)

    def _coerce_day(
        self,
        market: Market,
        day: date | datetime,
    ) -> date:
        if isinstance(day, datetime):
            if day.tzinfo is None:
                return day.date()
            return day.astimezone(self.timezone(market)).date()
        return day

    # ------------------------------------------------------------------
    # Holidays and trading days
    # ------------------------------------------------------------------

    def holidays(
        self,
        market: str | Market | AssetClass | Instrument,
        year: int,
    ) -> tuple[date, ...]:
        """Return sorted holiday dates for ``market`` in ``year``."""
        resolved = self.resolve_market(market)
        spec = _MARKET_SPECS[resolved]
        built_in: frozenset[date]
        if spec.holiday_family is None:
            built_in = frozenset()
        else:
            built_in = _fixed_holidays(spec.holiday_family, year)
        extra = self._extra_holidays.get(resolved, frozenset())
        return tuple(sorted(d for d in built_in | extra if d.year == year))

    def is_holiday(
        self, market: str | Market | AssetClass | Instrument, day: date | datetime
    ) -> bool:
        """True when ``day`` is a listed market holiday."""
        resolved = self.resolve_market(market)
        spec = _MARKET_SPECS[resolved]
        if spec.always_open:
            return False
        target = self._coerce_day(resolved, day)
        return target in self.holidays(resolved, target.year)

    def is_trading_day(
        self, market: str | Market | AssetClass | Instrument, day: date | datetime
    ) -> bool:
        """True when ``market`` has a trading session on ``day``."""
        resolved = self.resolve_market(market)
        spec = _MARKET_SPECS[resolved]
        if spec.always_open:
            return True
        target = self._coerce_day(resolved, day)
        if target.weekday() not in spec.weekdays:
            return False
        return not self.is_holiday(resolved, target)

    def trading_days(
        self,
        market: str | Market | AssetClass | Instrument,
        start: date,
        end: date,
    ) -> list[date]:
        """Return all trading days in the inclusive ``start``..``end`` range."""
        resolved = self.resolve_market(market)
        if end < start:
            return []
        days: list[date] = []
        cursor = start
        while cursor <= end:
            if self.is_trading_day(resolved, cursor):
                days.append(cursor)
            cursor += timedelta(days=1)
        return days

    def next_trading_day(
        self, market: str | Market | AssetClass | Instrument, day: date | datetime
    ) -> date:
        """Return the first trading day strictly after ``day``."""
        resolved = self.resolve_market(market)
        cursor = self._coerce_day(resolved, day) + timedelta(days=1)
        for _ in range(400):
            if self.is_trading_day(resolved, cursor):
                return cursor
            cursor += timedelta(days=1)
        raise ValueError(f"No trading day found for market {resolved.value}")

    def previous_trading_day(
        self, market: str | Market | AssetClass | Instrument, day: date | datetime
    ) -> date:
        """Return the last trading day strictly before ``day``."""
        resolved = self.resolve_market(market)
        cursor = self._coerce_day(resolved, day) - timedelta(days=1)
        for _ in range(400):
            if self.is_trading_day(resolved, cursor):
                return cursor
            cursor -= timedelta(days=1)
        raise ValueError(f"No trading day found for market {resolved.value}")

    # ------------------------------------------------------------------
    # Sessions and market hours
    # ------------------------------------------------------------------

    def sessions(
        self, market: str | Market | AssetClass | Instrument, day: date | datetime
    ) -> tuple[MarketSession, ...]:
        """Return all sessions scheduled for ``day`` (empty when closed)."""
        resolved = self.resolve_market(market)
        spec = _MARKET_SPECS[resolved]
        target = self._coerce_day(resolved, day)
        if not self.is_trading_day(resolved, target):
            return ()
        tz = self.timezone(resolved)
        result: list[MarketSession] = []
        for open_time, close_time in spec.sessions:
            opens_at = datetime.combine(target, open_time, tzinfo=tz)
            closes_at = datetime.combine(target, close_time, tzinfo=tz)
            if close_time <= open_time:
                closes_at += timedelta(days=1)
            result.append(
                MarketSession(
                    market=resolved,
                    trading_date=target,
                    opens_at=opens_at,
                    closes_at=closes_at,
                )
            )
        return tuple(result)

    def session(
        self, market: str | Market | AssetClass | Instrument, day: date | datetime
    ) -> MarketSession | None:
        """Return the primary session for ``day``, or ``None`` if closed."""
        sessions = self.sessions(market, day)
        return sessions[0] if sessions else None

    def is_market_open(
        self, market: str | Market | AssetClass | Instrument, at: datetime
    ) -> bool:
        """True when ``market`` is trading at timestamp ``at`` (``[open, close)``)."""
        resolved, local = self._localize(market, at)
        spec = _MARKET_SPECS[resolved]
        if spec.always_open:
            return True
        local_day = local.date()
        for candidate_day in (local_day - timedelta(days=1), local_day):
            for trading_session in self.sessions(resolved, candidate_day):
                if trading_session.opens_at <= local < trading_session.closes_at:
                    return True
        return False

    def is_open(
        self, market: str | Market | AssetClass | Instrument, at: datetime
    ) -> bool:
        """Alias for :meth:`is_market_open`."""
        return self.is_market_open(market, at)

    def next_open(
        self, market: str | Market | AssetClass | Instrument, after: datetime
    ) -> datetime:
        """Return the next session open strictly after ``after`` (market-local tz)."""
        resolved, local = self._localize(market, after)
        spec = _MARKET_SPECS[resolved]
        if spec.always_open:
            return local
        cursor = local.date()
        for _ in range(370):
            for trading_session in self.sessions(resolved, cursor):
                if trading_session.opens_at > local:
                    return trading_session.opens_at
            cursor += timedelta(days=1)
        raise ValueError(f"No upcoming session found for market {resolved.value}")

    def next_close(
        self, market: str | Market | AssetClass | Instrument, after: datetime
    ) -> datetime | None:
        """Return the next session close strictly after ``after`` (local tz)."""
        resolved, local = self._localize(market, after)
        spec = _MARKET_SPECS[resolved]
        if spec.always_open:
            return None
        cursor = local.date() - timedelta(days=1)
        for _ in range(372):
            for trading_session in self.sessions(resolved, cursor):
                if trading_session.closes_at > local:
                    return trading_session.closes_at
            cursor += timedelta(days=1)
        return None

    def market_status(
        self, market: str | Market | AssetClass | Instrument, at: datetime
    ) -> MarketStatus:
        """Return a complete deterministic status snapshot for ``market`` at ``at``."""
        resolved, local = self._localize(market, at)
        spec = _MARKET_SPECS[resolved]
        is_open = self.is_market_open(resolved, local)
        if spec.always_open:
            reason = "always_open"
        elif is_open:
            reason = "open"
        elif local.weekday() not in spec.weekdays:
            reason = "weekend"
        elif self.is_holiday(resolved, local.date()):
            reason = "holiday"
        else:
            reason = "outside_hours"
        return MarketStatus(
            market=resolved,
            is_open=is_open,
            reason=reason,
            local_time=local,
            timestamp_utc=_coerce_utc(at),
            next_open=self.next_open(resolved, local),
            next_close=self.next_close(resolved, local),
        )


__all__ = [
    "Market",
    "MarketCalendar",
    "MarketSession",
    "MarketStatus",
]

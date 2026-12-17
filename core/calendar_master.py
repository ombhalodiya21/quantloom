"""Phase 4 dynamic contract master, holidays, sessions, and expiry calendar.

This module deliberately complements (rather than replaces) the pure Phase 3
:mod:`core.calendar` helpers. It adds:

- JSON-backed 2026-2027 exchange holidays (``data/holidays_2026_2027.json``)
- Session-aware ``is_market_open`` returning a JSON-friendly status dict
- SEBI late-2026 F&O expiry rules (NSE Tuesday / BSE Thursday) with holiday
  backward-shift handling
- A DuckDB-backed expiry-specific lot-size schedule (``contract_master``)

All timezone conversions use the standard library :mod:`zoneinfo` only.
"""

from __future__ import annotations

import calendar as _std_calendar
import json
import threading
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import duckdb

from core.contracts import AssetClass, utc_now

_DEFAULT_HOLIDAYS_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "holidays_2026_2027.json"
)

_EXCHANGE_ALIASES: dict[str, str] = {
    "NSE": "NSE",
    "NFO": "NSE",
    "NSE_FNO": "NSE",
    "INDIA_EQUITY": "NSE",
    "INDIA_FNO": "NSE",
    "BSE": "BSE",
    "BSE_FNO": "BSE",
    "US_EQUITY": "US_EQUITY",
    "US": "US_EQUITY",
    "NYSE": "US_EQUITY",
    "NASDAQ": "US_EQUITY",
    "CRYPTO": "CRYPTO",
}

_TUESDAY = 1
_THURSDAY = 3

# NSE index defaults (late-2026 verified) and BSE index defaults.
_DEFAULT_INDEX_LOTS: dict[str, int] = {
    "NFO:NIFTY": 65,
    "NFO:BANKNIFTY": 30,
    "NFO:FINNIFTY": 60,
    "NFO:MIDCPNIFTY": 120,
    "NFO:NIFTYNXT50": 25,
    "NFO:SENSEX": 20,
    "NFO:BANKEX": 30,
}

_BSE_UNDERLYINGS = frozenset({"SENSEX", "BANKEX"})
_WEEKLY_NSE_UNDERLYINGS = frozenset({"NIFTY"})
_WEEKLY_BSE_UNDERLYINGS = frozenset({"SENSEX"})


def _to_utc(value: datetime | None) -> datetime:
    if value is None:
        return utc_now()
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _to_date(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        try:
            return date.fromisoformat(text)
        except ValueError:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    raise TypeError(f"Unsupported date value: {value!r}")


def _normalize_exchange(exchange: str) -> str:
    key = str(exchange).strip().upper()
    return _EXCHANGE_ALIASES.get(key, key)


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:  # pragma: no cover - environment guard
        raise RuntimeError(
            f"Timezone data for {name!r} is unavailable. Install the 'tzdata' "
            "package (required on Windows)."
        ) from exc


def _last_weekday_of_month(year: int, month: int, weekday: int) -> date:
    last_day = _std_calendar.monthrange(year, month)[1]
    last = date(year, month, last_day)
    offset = (last.weekday() - weekday) % 7
    return last - timedelta(days=offset)


def _is_last_weekday_of_month(day: date, weekday: int) -> bool:
    return _last_weekday_of_month(day.year, day.month, weekday) == day


def _resolve_db_path(source: Any) -> Path:
    """Resolve a MarketStore, Settings, directory, or ``.duckdb`` file to a path."""
    if source is None:
        from core.config import get_settings

        path = Path(get_settings().data_dir) / "quantloom.duckdb"
    elif hasattr(source, "db_path"):
        path = Path(source.db_path)
    elif hasattr(source, "data_dir"):
        path = Path(source.data_dir) / "quantloom.duckdb"
    elif isinstance(source, (str, Path)):
        candidate = Path(source)
        if candidate.suffix.lower() == ".duckdb" or candidate.name == "quantloom.duckdb":
            path = candidate
        elif candidate.exists() and candidate.is_file():
            path = candidate
        else:
            candidate.mkdir(parents=True, exist_ok=True)
            path = candidate / "quantloom.duckdb"
    else:
        raise TypeError(f"Unsupported database source: {type(source).__name__}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


class MarketCalendar:
    """Holiday-aware exchange calendar and F&O expiry schedule."""

    def __init__(
        self,
        holidays: Mapping[str, Iterable[date | datetime | str]] | None = None,
        *,
        holidays_path: str | Path | None = None,
    ) -> None:
        if holidays is None:
            path = Path(holidays_path) if holidays_path is not None else _DEFAULT_HOLIDAYS_PATH
            raw = json.loads(path.read_text(encoding="utf-8"))
        else:
            raw = holidays

        self._holidays: dict[str, frozenset[date]] = {}
        if isinstance(raw, Mapping):
            for exchange, values in raw.items():
                key = _normalize_exchange(str(exchange))
                parsed = {_to_date(item) for item in values}
                self._holidays[key] = self._holidays.get(key, frozenset()) | frozenset(
                    parsed
                )

    # ------------------------------------------------------------------
    # Trading days / holidays
    # ------------------------------------------------------------------

    def holidays(self, exchange: str) -> frozenset[date]:
        """Return the configured holiday set for ``exchange``."""
        normalized = _normalize_exchange(exchange)
        if normalized == "CRYPTO":
            return frozenset()
        return self._holidays.get(normalized, frozenset())

    def is_trading_day(self, exchange: str, d: date) -> bool:
        """False on weekends or listed holidays; always True for CRYPTO."""
        normalized = _normalize_exchange(exchange)
        if normalized == "CRYPTO":
            return True
        day = _to_date(d)
        if day.weekday() >= 5:
            return False
        return day not in self._holidays.get(normalized, frozenset())

    def previous_trading_day(self, exchange: str, d: date) -> date:
        """Return the immediately preceding trading day strictly before ``d``."""
        cursor = _to_date(d) - timedelta(days=1)
        for _ in range(400):
            if self.is_trading_day(exchange, cursor):
                return cursor
            cursor -= timedelta(days=1)
        raise ValueError(f"No preceding trading day found for exchange {exchange!r}")

    def next_trading_day(self, exchange: str, d: date) -> date:
        """Return the immediately following trading day strictly after ``d``."""
        cursor = _to_date(d) + timedelta(days=1)
        for _ in range(400):
            if self.is_trading_day(exchange, cursor):
                return cursor
            cursor += timedelta(days=1)
        raise ValueError(f"No following trading day found for exchange {exchange!r}")

    # ------------------------------------------------------------------
    # Live session status
    # ------------------------------------------------------------------

    @staticmethod
    def _coerce_asset_class(asset_class: AssetClass | str) -> AssetClass:
        if isinstance(asset_class, AssetClass):
            return asset_class
        try:
            return AssetClass(str(asset_class).strip().lower())
        except ValueError as exc:
            raise ValueError(f"Unsupported asset class: {asset_class!r}") from exc

    @staticmethod
    def _status(
        *,
        is_open: bool,
        session: str,
        exchange_tz: str,
        local: datetime,
    ) -> dict[str, Any]:
        return {
            "is_open": is_open,
            "session": session,
            "exchange_tz": exchange_tz,
            "local_time": local.isoformat(timespec="seconds"),
        }

    def is_market_open(
        self,
        asset_class: AssetClass | str,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Return session status for ``asset_class`` at ``now_utc``."""
        resolved = self._coerce_asset_class(asset_class)
        now = _to_utc(now_utc)

        if resolved is AssetClass.CRYPTO:
            return self._status(
                is_open=True,
                session="regular",
                exchange_tz="UTC",
                local=now,
            )

        if resolved in (AssetClass.INDIA_EQUITY, AssetClass.INDIA_FNO):
            tz_name = "Asia/Kolkata"
            local = now.astimezone(_zone(tz_name))
            trading_day = self.is_trading_day("NSE", local.date())
            clock = local.time()
            if not trading_day:
                session = "closed"
            elif time(9, 0) <= clock < time(9, 15):
                session = "pre_open"
            elif time(9, 15) <= clock < time(15, 30):
                session = "regular"
            else:
                session = "closed"
            return self._status(
                is_open=session != "closed",
                session=session,
                exchange_tz=tz_name,
                local=local,
            )

        if resolved is AssetClass.US_EQUITY:
            tz_name = "America/New_York"
            local = now.astimezone(_zone(tz_name))
            trading_day = self.is_trading_day("US_EQUITY", local.date())
            clock = local.time()
            is_regular = trading_day and time(9, 30) <= clock < time(16, 0)
            return self._status(
                is_open=is_regular,
                session="regular" if is_regular else "closed",
                exchange_tz=tz_name,
                local=local,
            )

        # FOREX / COMMODITY / GLOBAL_INDEX: Mon-Fri active window in UTC.
        is_weekday = now.weekday() < 5
        return self._status(
            is_open=is_weekday,
            session="regular" if is_weekday else "closed",
            exchange_tz="UTC",
            local=now,
        )

    # ------------------------------------------------------------------
    # SEBI late-2026 F&O expiry schedule
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_underlying(underlying: str) -> tuple[str, str, int, bool]:
        """Return ``(exchange, symbol, weekday, has_weekly)`` for an underlying."""
        raw = str(underlying).strip().upper()
        if not raw:
            raise ValueError("underlying must be a non-empty canonical id")
        if ":" in raw:
            prefix, symbol = raw.split(":", 1)
        else:
            prefix, symbol = "", raw

        if prefix == "BSE" or symbol in _BSE_UNDERLYINGS:
            exchange = "BSE"
            weekday = _THURSDAY
            has_weekly = prefix != "NSE" and symbol in _WEEKLY_BSE_UNDERLYINGS
            return exchange, symbol, weekday, has_weekly

        exchange = "NSE"
        weekday = _TUESDAY
        has_weekly = prefix != "BSE" and symbol in _WEEKLY_NSE_UNDERLYINGS
        return exchange, symbol, weekday, has_weekly

    def _build_expiry(self, exchange: str, scheduled: date, cycle: str) -> dict[str, Any]:
        if self.is_trading_day(exchange, scheduled):
            expiry = scheduled
            shifted_from: str | None = None
        else:
            expiry = self.previous_trading_day(exchange, scheduled)
            shifted_from = scheduled.isoformat()
        return {
            "expiry_date": expiry.isoformat(),
            "cycle": cycle,
            "is_expiry_day": True,
            "shifted_from": shifted_from,
        }

    def get_upcoming_expiries(
        self,
        underlying: str,
        from_date: date,
        count: int = 4,
    ) -> list[dict[str, Any]]:
        """Return holiday-adjusted upcoming expiries for ``underlying``."""
        if count <= 0:
            return []
        exchange, _symbol, weekday, has_weekly = self._resolve_underlying(underlying)
        start = _to_date(from_date)
        results: list[dict[str, Any]] = []

        if has_weekly:
            # Find the first scheduled weekday on or after ``start``.
            offset = (weekday - start.weekday()) % 7
            scheduled = start + timedelta(days=offset)
            guard = 0
            while len(results) < count and guard < 5000:
                guard += 1
                cycle = (
                    "monthly"
                    if _is_last_weekday_of_month(scheduled, weekday)
                    else "weekly"
                )
                results.append(self._build_expiry(exchange, scheduled, cycle))
                scheduled += timedelta(days=7)
            return results[:count]

        # Monthly-only: last Tuesday (NSE) or last Thursday (BSE) of each month.
        year, month = start.year, start.month
        guard = 0
        while len(results) < count and guard < 1200:
            guard += 1
            scheduled = _last_weekday_of_month(year, month, weekday)
            if scheduled >= start:
                results.append(self._build_expiry(exchange, scheduled, "monthly"))
            if month == 12:
                year, month = year + 1, 1
            else:
                month += 1
        return results[:count]


class ContractMaster:
    """DuckDB-backed expiry-specific lot-size and tick-size schedule."""

    _SCHEMA = """
    CREATE TABLE IF NOT EXISTS contract_master (
        canonical_id VARCHAR,
        expiry_date DATE,
        lot_size INTEGER,
        tick_size DOUBLE,
        updated_at TIMESTAMPTZ,
        PRIMARY KEY (canonical_id, expiry_date)
    )
    """

    _UPSERT_SQL = """
    INSERT INTO contract_master (
        canonical_id, expiry_date, lot_size, tick_size, updated_at
    ) VALUES (?, ?, ?, ?, ?)
    ON CONFLICT (canonical_id, expiry_date) DO UPDATE SET
        lot_size = excluded.lot_size,
        tick_size = excluded.tick_size,
        updated_at = excluded.updated_at
    """

    def __init__(
        self,
        source: Any = None,
        *,
        db_path: str | Path | None = None,
        store: Any = None,
    ) -> None:
        if db_path is not None:
            source = db_path
        elif store is not None:
            source = store
        self.db_path = _resolve_db_path(source)
        self._lock = threading.RLock()
        self._init_schema()
        self._seed_defaults_if_empty()

    @contextmanager
    def _connect(self) -> Iterator[duckdb.DuckDBPyConnection]:
        con = duckdb.connect(str(self.db_path))
        try:
            con.execute("SET TimeZone = 'UTC'")
            yield con
        finally:
            con.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as con:
            con.execute(self._SCHEMA)

    def _seed_defaults_if_empty(self) -> None:
        with self._lock, self._connect() as con:
            row = con.execute("SELECT COUNT(*) FROM contract_master").fetchone()
        if row is not None and int(row[0]) > 0:
            return
        nse_expiry = _last_weekday_of_month(2026, 12, _TUESDAY)
        bse_expiry = _last_weekday_of_month(2026, 12, _THURSDAY)
        records = [
            {
                "canonical_id": canonical_id,
                "expiry_date": bse_expiry if symbol in _BSE_UNDERLYINGS else nse_expiry,
                "lot_size": lot_size,
                "tick_size": 0.05,
            }
            for canonical_id, lot_size in _DEFAULT_INDEX_LOTS.items()
            for symbol in (canonical_id.split(":", 1)[1],)
        ]
        self.upsert_lot_schedule(records)

    def upsert_lot_schedule(
        self, records: Iterable[Mapping[str, Any]] | Mapping[str, Any]
    ) -> int:
        """Upsert one or more expiry-specific contract lots."""
        if isinstance(records, Mapping):
            items: Iterable[Mapping[str, Any]] = [records]
        else:
            items = records
        rows: list[tuple[Any, ...]] = []
        now = utc_now()
        for record in items:
            canonical_id = str(record["canonical_id"]).strip().upper()
            expiry_date = _to_date(record["expiry_date"])
            lot_size = int(record["lot_size"])
            if lot_size <= 0:
                raise ValueError("lot_size must be a positive integer")
            raw_tick = record.get("tick_size")
            tick_size = 0.05 if raw_tick is None else float(raw_tick)
            if tick_size <= 0:
                raise ValueError("tick_size must be positive")
            rows.append((canonical_id, expiry_date, lot_size, tick_size, now))
        if not rows:
            return 0
        with self._lock, self._connect() as con:
            con.executemany(self._UPSERT_SQL, rows)
        return len(rows)

    def get_lot_size(
        self,
        canonical_id: str,
        expiry_date: date | None = None,
    ) -> int:
        """Return exact expiry-specific lot size, latest fallback, or 1."""
        key = str(canonical_id).strip().upper()
        with self._lock, self._connect() as con:
            if expiry_date is not None:
                target = _to_date(expiry_date)
                row = con.execute(
                    "SELECT lot_size FROM contract_master "
                    "WHERE canonical_id = ? AND expiry_date = ?",
                    [key, target],
                ).fetchone()
                if row is not None and row[0] is not None:
                    return int(row[0])
            fallback = con.execute(
                "SELECT lot_size FROM contract_master WHERE canonical_id = ? "
                "ORDER BY expiry_date DESC, updated_at DESC LIMIT 1",
                [key],
            ).fetchone()
        if fallback is not None and fallback[0] is not None:
            return int(fallback[0])
        return 1

    def get_lot_schedule(self, canonical_id: str) -> list[dict[str, Any]]:
        """Return all stored schedule rows for ``canonical_id`` in date order."""
        key = str(canonical_id).strip().upper()
        with self._lock, self._connect() as con:
            fetched = con.execute(
                "SELECT canonical_id, expiry_date, lot_size, tick_size, updated_at "
                "FROM contract_master WHERE canonical_id = ? ORDER BY expiry_date ASC",
                [key],
            ).fetchall()
        return [
            {
                "canonical_id": row[0],
                "expiry_date": row[1].isoformat()
                if isinstance(row[1], date)
                else str(row[1]),
                "lot_size": int(row[2]),
                "tick_size": float(row[3]),
                "updated_at": row[4].isoformat()
                if isinstance(row[4], datetime)
                else str(row[4]),
            }
            for row in fetched
        ]


__all__ = [
    "ContractMaster",
    "MarketCalendar",
]

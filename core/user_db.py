"""SQLite (WAL) local user-state store for local mode.

In public mode visitor state lives in browser IndexedDB; server-side watchlist
routes are gated with HTTP 403 before this store is ever consulted.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.config import Settings, get_settings
from core.contracts import WatchlistItem

_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS watchlists (
        canonical_id TEXT PRIMARY KEY,
        symbol TEXT NOT NULL DEFAULT '',
        asset_class TEXT,
        added_at TEXT NOT NULL,
        notes TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chart_drawings (
        id TEXT PRIMARY KEY,
        canonical_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        payload TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS alert_rules (
        id TEXT PRIMARY KEY,
        canonical_id TEXT NOT NULL,
        payload TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS paper_orders (
        id TEXT PRIMARY KEY,
        canonical_id TEXT NOT NULL,
        payload TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS journal_entries (
        id TEXT PRIMARY KEY,
        canonical_id TEXT,
        payload TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
)


def _resolve_settings(
    settings: Settings | str | Path | None,
    data_dir: str | Path | None,
) -> Settings:
    if isinstance(settings, Settings):
        if data_dir is not None:
            return settings.model_copy(update={"data_dir": Path(data_dir)})
        return settings
    if settings is not None:
        return Settings(_env_file=None, data_dir=Path(settings))
    if data_dir is not None:
        return Settings(_env_file=None, data_dir=Path(data_dir))
    return get_settings()


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso_utc(value: datetime) -> str:
    return _to_utc(value).isoformat().replace("+00:00", "Z")


class UserStateStore:
    """Embedded SQLite store (WAL mode) for local watchlists and settings."""

    def __init__(
        self,
        settings: Settings | str | Path | None = None,
        *,
        data_dir: str | Path | None = None,
    ) -> None:
        self.settings = _resolve_settings(settings, data_dir)
        self.data_dir = Path(self.settings.data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "user_state.db"
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(str(self.db_path), timeout=5.0)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA busy_timeout=5000")
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            con.execute("PRAGMA foreign_keys=ON")
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as con:
            for statement in _SCHEMA_STATEMENTS:
                con.execute(statement)

    def close(self) -> None:
        """Release resources (connections are opened per operation)."""
        with self._lock:
            return None

    # ------------------------------------------------------------------
    # Watchlists
    # ------------------------------------------------------------------

    def list_watchlists(self) -> list[WatchlistItem]:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT canonical_id, symbol, asset_class, added_at, notes "
                "FROM watchlists ORDER BY added_at ASC, canonical_id ASC"
            ).fetchall()
        return [self._row_to_watchlist(row) for row in rows]

    def get_watchlist(self, canonical_id: str) -> WatchlistItem | None:
        with self._lock, self._connect() as con:
            row = con.execute(
                "SELECT canonical_id, symbol, asset_class, added_at, notes "
                "FROM watchlists WHERE canonical_id = ?",
                (canonical_id,),
            ).fetchone()
        return None if row is None else self._row_to_watchlist(row)

    def upsert_watchlist(self, item: WatchlistItem | Mapping[str, Any]) -> WatchlistItem:
        record = item if isinstance(item, WatchlistItem) else WatchlistItem.model_validate(item)
        asset_class = record.asset_class.value if record.asset_class is not None else None
        with self._lock, self._connect() as con:
            con.execute(
                """
                INSERT INTO watchlists (canonical_id, symbol, asset_class, added_at, notes)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(canonical_id) DO UPDATE SET
                    symbol = excluded.symbol,
                    asset_class = excluded.asset_class,
                    added_at = excluded.added_at,
                    notes = excluded.notes
                """,
                (
                    record.canonical_id,
                    record.symbol,
                    asset_class,
                    _iso_utc(record.added_at),
                    record.notes,
                ),
            )
        return record

    def delete_watchlist(self, canonical_id: str) -> bool:
        with self._lock, self._connect() as con:
            cursor = con.execute(
                "DELETE FROM watchlists WHERE canonical_id = ?", (canonical_id,)
            )
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # User settings
    # ------------------------------------------------------------------

    def set_setting(self, key: str, value: str | Any) -> None:
        if not isinstance(key, str) or not key:
            raise ValueError("setting key must be a non-empty string")
        stored = value if isinstance(value, str) else json.dumps(value, separators=(",", ":"))
        with self._lock, self._connect() as con:
            con.execute(
                """
                INSERT INTO user_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, stored, _iso_utc(datetime.now(UTC))),
            )

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._lock, self._connect() as con:
            row = con.execute(
                "SELECT value FROM user_settings WHERE key = ?", (key,)
            ).fetchone()
        return default if row is None else str(row["value"])

    def list_settings(self) -> dict[str, str]:
        with self._lock, self._connect() as con:
            rows = con.execute(
                "SELECT key, value FROM user_settings ORDER BY key ASC"
            ).fetchall()
        return {str(row["key"]): str(row["value"]) for row in rows}

    def delete_setting(self, key: str) -> bool:
        with self._lock, self._connect() as con:
            cursor = con.execute("DELETE FROM user_settings WHERE key = ?", (key,))
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Convenience aliases
    # ------------------------------------------------------------------

    def add_watchlist_item(self, item: WatchlistItem | Mapping[str, Any]) -> WatchlistItem:
        return self.upsert_watchlist(item)

    def remove_watchlist_item(self, canonical_id: str) -> bool:
        return self.delete_watchlist(canonical_id)

    def get_watchlist_items(self) -> list[WatchlistItem]:
        return self.list_watchlists()

    def get_all_settings(self) -> dict[str, str]:
        return self.list_settings()

    @staticmethod
    def _row_to_watchlist(row: sqlite3.Row) -> WatchlistItem:
        return WatchlistItem.model_validate(
            {
                "canonical_id": row["canonical_id"],
                "symbol": row["symbol"],
                "asset_class": row["asset_class"],
                "added_at": row["added_at"],
                "notes": row["notes"],
            }
        )

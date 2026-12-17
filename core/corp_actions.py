"""Deterministic corporate-action storage and split/bonus bar adjustment.

Corporate actions live in the dedicated DuckDB ``corporate_actions`` table.
Raw OHLCV rows in ``ohlcv_bars`` are never mutated; adjustment happens on a
fresh copy of the requested bars via :meth:`CorporateActionEngine.adjust_bars`.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb

from core.calendar_master import _resolve_db_path, _to_date

_VALID_ACTION_TYPES = frozenset({"split", "bonus", "dividend"})
_PRICE_FIELDS = ("open", "high", "low", "close")


def _bar_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text)
        except ValueError:
            try:
                return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
            except ValueError:
                return None
    return None


class CorporateActionEngine:
    """DuckDB corporate-action store with pure backward bar adjustment."""

    _SCHEMA = """
    CREATE TABLE IF NOT EXISTS corporate_actions (
        canonical_id VARCHAR,
        ex_date DATE,
        action_type VARCHAR,
        ratio DOUBLE,
        cash_amount DOUBLE,
        PRIMARY KEY (canonical_id, ex_date, action_type)
    )
    """

    _UPSERT_SQL = """
    INSERT INTO corporate_actions (
        canonical_id, ex_date, action_type, ratio, cash_amount
    ) VALUES (?, ?, ?, ?, ?)
    ON CONFLICT (canonical_id, ex_date, action_type) DO UPDATE SET
        ratio = excluded.ratio,
        cash_amount = excluded.cash_amount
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

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def upsert_actions(
        self, actions: Iterable[Mapping[str, Any]] | Mapping[str, Any]
    ) -> int:
        """Upsert one or more split/bonus/dividend actions."""
        if isinstance(actions, Mapping):
            items: Iterable[Mapping[str, Any]] = [actions]
        else:
            items = actions
        rows: list[tuple[Any, ...]] = []
        for action in items:
            canonical_id = str(action["canonical_id"]).strip().upper()
            ex_date = _to_date(action["ex_date"])
            action_type = str(action["action_type"]).strip().lower()
            if action_type not in _VALID_ACTION_TYPES:
                raise ValueError(f"Unsupported corporate action type: {action_type!r}")
            raw_ratio = action.get("ratio")
            ratio = None if raw_ratio is None else float(raw_ratio)
            if action_type in {"split", "bonus"}:
                if ratio is None or ratio <= 0:
                    raise ValueError("split/bonus actions require a positive ratio")
            elif ratio is not None and ratio <= 0:
                raise ValueError("ratio must be positive when supplied")
            raw_cash = action.get("cash_amount")
            cash_amount = None if raw_cash is None else float(raw_cash)
            rows.append((canonical_id, ex_date, action_type, ratio, cash_amount))
        if not rows:
            return 0
        with self._lock, self._connect() as con:
            con.executemany(self._UPSERT_SQL, rows)
        return len(rows)

    def upsert_action(self, action: Mapping[str, Any]) -> int:
        """Convenience wrapper for upserting a single action."""
        return self.upsert_actions([action])

    def get_actions(self, canonical_id: str) -> list[dict[str, Any]]:
        """Return stored actions for ``canonical_id`` ordered by ex-date."""
        key = str(canonical_id).strip().upper()
        with self._lock, self._connect() as con:
            fetched = con.execute(
                "SELECT canonical_id, ex_date, action_type, ratio, cash_amount "
                "FROM corporate_actions WHERE canonical_id = ? "
                "ORDER BY ex_date ASC, action_type ASC",
                [key],
            ).fetchall()
        results: list[dict[str, Any]] = []
        for row in fetched:
            ex_date = row[1]
            results.append(
                {
                    "canonical_id": row[0],
                    "ex_date": ex_date.isoformat()
                    if isinstance(ex_date, (date, datetime))
                    else str(ex_date),
                    "action_type": row[2],
                    "ratio": None if row[3] is None else float(row[3]),
                    "cash_amount": None if row[4] is None else float(row[4]),
                }
            )
        return results

    # ------------------------------------------------------------------
    # Pure backward adjustment
    # ------------------------------------------------------------------

    @staticmethod
    def adjust_bars(
        bars: list[dict[str, Any]],
        actions: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Return a new list with pre-ex-date bars adjusted for splits/bonuses.

        For every ``split`` or ``bonus`` action with ``ex_date`` and ``ratio``,
        bars strictly before ``ex_date`` have OHLC divided by ``ratio`` and
        volume multiplied by ``ratio``. Input bars and actions are never mutated.
        """
        effective: list[tuple[date, float]] = []
        for action in actions or []:
            action_type = str(action.get("action_type", "")).strip().lower()
            if action_type not in {"split", "bonus"}:
                continue
            raw_ex_date = action.get("ex_date")
            if raw_ex_date is None:
                continue
            ex_date = _to_date(raw_ex_date)
            raw_ratio = action.get("ratio")
            if raw_ratio is None:
                continue
            ratio = float(raw_ratio)
            if ratio <= 0:
                continue
            effective.append((ex_date, ratio))

        adjusted_bars: list[dict[str, Any]] = []
        for bar in bars:
            clone = dict(bar)
            if effective:
                date_value = _bar_date(clone.get("timestamp"))
                if date_value is not None:
                    factor = 1.0
                    for ex_date, ratio in effective:
                        if date_value < ex_date:
                            factor *= ratio
                    if factor != 1.0:
                        for field in _PRICE_FIELDS:
                            value = clone.get(field)
                            if value is not None:
                                clone[field] = round(float(value) / factor, 4)
                        volume = clone.get("volume")
                        if volume is not None:
                            clone["volume"] = round(float(volume) * factor, 4)
            adjusted_bars.append(clone)
        return adjusted_bars


__all__ = [
    "CorporateActionEngine",
]

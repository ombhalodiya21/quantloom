"""Indian cash-market delivery flow and FII / DII activity stores."""

from __future__ import annotations

import io
import re
import threading
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb
import httpx
import pandas as pd
from pydantic import BaseModel, ConfigDict

from core.config import Settings
from core.storage import MarketStore
from modules.derivatives.nse_chain_provider import NSE_HEADERS, NSE_HOME_URL

_SYMBOL_RE = re.compile(r"[^A-Z0-9._/-]")
_NSE_FII_DII_URL = "https://www.nseindia.com/api/fiidiiTradeReact"


class StaleBhavcopyDateError(ValueError):
    """Raised when NSE serves a prior session's bhavcopy on a holiday."""


class DeliveryFlowItem(BaseModel):
    """Latest delivery metric with its 20-day baseline and spike ratio."""

    model_config = ConfigDict(extra="forbid")

    canonical_id: str
    symbol: str
    trade_date: date
    close: float
    traded_qty: float = 0.0
    deliverable_qty: float = 0.0
    delivery_pct: float
    avg_20d_delivery_pct: float
    spike_ratio: float
    turnover_cr: float = 0.0
    is_spike: bool = False


class FiiDiiDay(BaseModel):
    """One trading day of FII / DII cash-market net activity (₹ Crore)."""

    model_config = ConfigDict(extra="forbid")

    trade_date: date
    fii_net_cr: float = 0.0
    dii_net_cr: float = 0.0
    fii_buy_cr: float | None = None
    fii_sell_cr: float | None = None
    dii_buy_cr: float | None = None
    dii_sell_cr: float | None = None
    source: str = "nse"


def _to_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y", "%d-%b-%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unsupported date value: {value!r}")


def _to_float(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int | float):
        if isinstance(value, float) and pd.isna(value):
            return 0.0
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text or text in {"-", "--", "NA", "N/A"}:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return _to_float(value)


def _clean_symbol(symbol: Any) -> str:
    return str(symbol).strip().upper()


def _canonical_symbol(symbol: str) -> str:
    safe = _SYMBOL_RE.sub("_", symbol.strip().upper()).strip("_")
    return f"NSE:{safe or 'UNKNOWN'}"


def _column(frame: pd.DataFrame, *candidates: str) -> str | None:
    lookup = {str(column).strip().upper(): str(column) for column in frame.columns}
    for candidate in candidates:
        found = lookup.get(candidate.upper())
        if found is not None:
            return found
    return None


def _strip_frame(frame: pd.DataFrame) -> pd.DataFrame:
    stripped = frame.copy()
    stripped.columns = [
        str(column).replace("\ufeff", "").strip() for column in stripped.columns
    ]
    for column in stripped.columns:
        stripped[column] = stripped[column].map(
            lambda value: value.strip() if isinstance(value, str) else value
        )
    return stripped


def parse_sec_bhavdata_full(
    csv_text: str,
    expected_date: date | None = None,
    *,
    series: str | None = "EQ",
) -> list[dict[str, Any]]:
    """Parse NSE ``sec_bhavdata_full`` CSV with whitespace-safe casting.

    The raw archive pads headers and values with spaces; every header and cell
    is stripped before numeric conversion. When ``expected_date`` is supplied
    the internal ``DATE1`` column must match or
    :class:`StaleBhavcopyDateError` is raised (holiday duplicate guard).
    """
    if not isinstance(csv_text, str) or not csv_text.strip():
        return []

    frame = pd.read_csv(io.StringIO(csv_text), dtype=str, skipinitialspace=True)
    frame = _strip_frame(frame)
    if frame.empty:
        return []

    date_column = _column(frame, "DATE1", "DATE")
    symbol_column = _column(frame, "SYMBOL")
    series_column = _column(frame, "SERIES")
    if date_column is None or symbol_column is None:
        raise ValueError("Bhavcopy is missing DATE1 or SYMBOL columns")

    dates = {_to_date(value) for value in frame[date_column].dropna().tolist()}
    if expected_date is not None:
        expected = _to_date(expected_date)
        if dates != {expected}:
            served = ", ".join(sorted(item.isoformat() for item in dates)) or "none"
            raise StaleBhavcopyDateError(
                f"NSE bhavcopy DATE1 {served} does not match requested "
                f"{expected.isoformat()}."
            )

    if series is not None and series_column is not None:
        wanted = str(series).strip().upper()
        frame = frame[frame[series_column].str.upper() == wanted]

    close_column = _column(frame, "CLOSE_PRICE", "CLOSE")
    traded_column = _column(frame, "TTL_TRD_QNTY", "TRADED_QTY", "TTL_TRD_QTY")
    deliverable_column = _column(frame, "DELIV_QTY", "DELIVERABLE_QTY")
    delivery_pct_column = _column(frame, "DELIV_PER", "DELIVERY_PER")
    turnover_column = _column(frame, "TURNOVER_LACS", "TURNOVER_LAC")

    records: list[dict[str, Any]] = []
    for _, row in frame.iterrows():
        symbol = _clean_symbol(row[symbol_column])
        if not symbol:
            continue
        row_date = _to_date(row[date_column])
        traded_qty = (
            _to_float(row[traded_column]) if traded_column is not None else 0.0
        )
        deliverable_qty = (
            _to_float(row[deliverable_column])
            if deliverable_column is not None
            else 0.0
        )
        delivery_pct = (
            _to_float(row[delivery_pct_column])
            if delivery_pct_column is not None
            else 0.0
        )
        if delivery_pct <= 0 and traded_qty > 0:
            delivery_pct = deliverable_qty / traded_qty * 100.0
        turnover_cr = (
            _to_float(row[turnover_column]) / 100.0
            if turnover_column is not None
            else 0.0
        )
        records.append(
            {
                "canonical_id": _canonical_symbol(symbol),
                "symbol": symbol,
                "trade_date": row_date,
                "close": _to_float(row[close_column]) if close_column else 0.0,
                "traded_qty": traded_qty,
                "deliverable_qty": deliverable_qty,
                "delivery_pct": delivery_pct,
                "turnover_cr": turnover_cr,
            }
        )
    return records


class IndiaEquityFlowService:
    """DuckDB-backed delivery-% spike detector and FII/DII activity store."""

    _SCHEMA = (
        """
        CREATE TABLE IF NOT EXISTS india_delivery_flow (
            canonical_id VARCHAR NOT NULL,
            symbol VARCHAR NOT NULL,
            trade_date DATE NOT NULL,
            close DOUBLE NOT NULL DEFAULT 0,
            traded_qty DOUBLE NOT NULL DEFAULT 0,
            deliverable_qty DOUBLE NOT NULL DEFAULT 0,
            delivery_pct DOUBLE NOT NULL DEFAULT 0,
            turnover_cr DOUBLE NOT NULL DEFAULT 0,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT current_timestamp,
            PRIMARY KEY (canonical_id, trade_date)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS india_fii_dii (
            trade_date DATE PRIMARY KEY,
            fii_net_cr DOUBLE NOT NULL DEFAULT 0,
            dii_net_cr DOUBLE NOT NULL DEFAULT 0,
            fii_buy_cr DOUBLE,
            fii_sell_cr DOUBLE,
            dii_buy_cr DOUBLE,
            dii_sell_cr DOUBLE,
            source VARCHAR NOT NULL DEFAULT 'nse',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT current_timestamp
        )
        """,
    )

    _DELIVERY_UPSERT = """
    INSERT INTO india_delivery_flow (
        canonical_id, symbol, trade_date, close, traded_qty, deliverable_qty,
        delivery_pct, turnover_cr
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT (canonical_id, trade_date) DO UPDATE SET
        symbol = excluded.symbol,
        close = excluded.close,
        traded_qty = excluded.traded_qty,
        deliverable_qty = excluded.deliverable_qty,
        delivery_pct = excluded.delivery_pct,
        turnover_cr = excluded.turnover_cr,
        updated_at = now()
    """

    _FII_DII_UPSERT = """
    INSERT INTO india_fii_dii (
        trade_date, fii_net_cr, dii_net_cr, fii_buy_cr, fii_sell_cr,
        dii_buy_cr, dii_sell_cr, source
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT (trade_date) DO UPDATE SET
        fii_net_cr = excluded.fii_net_cr,
        dii_net_cr = excluded.dii_net_cr,
        fii_buy_cr = excluded.fii_buy_cr,
        fii_sell_cr = excluded.fii_sell_cr,
        dii_buy_cr = excluded.dii_buy_cr,
        dii_sell_cr = excluded.dii_sell_cr,
        source = excluded.source,
        updated_at = now()
    """

    def __init__(
        self,
        store: MarketStore | Settings | str | Path | None = None,
        *,
        data_dir: str | Path | None = None,
        db_path: str | Path | None = None,
    ) -> None:
        if isinstance(store, MarketStore):
            self.store: MarketStore | None = store
            self.settings = store.settings
            self.db_path = Path(store.db_path)
        else:
            self.store = None
            if isinstance(store, Settings):
                self.settings = store
            elif store is not None:
                self.settings = Settings(_env_file=None, data_dir=Path(store))
            elif data_dir is not None:
                self.settings = Settings(_env_file=None, data_dir=Path(data_dir))
            else:
                self.settings = Settings(_env_file=None, data_dir=Path("data"))
            base = Path(self.settings.data_dir)
            self.db_path = (
                Path(db_path) if db_path is not None else base / "quantloom.duckdb"
            )
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.last_fii_dii_source = "cache"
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
            for statement in self._SCHEMA:
                con.execute(statement)

    # ------------------------------------------------------------------
    # Delivery bhavcopy
    # ------------------------------------------------------------------

    def parse_sec_bhavdata_full(
        self,
        csv_text: str,
        expected_date: date | None = None,
        *,
        series: str | None = "EQ",
    ) -> list[dict[str, Any]]:
        """Parse and persist one NSE delivery bhavcopy file."""
        records = parse_sec_bhavdata_full(
            csv_text, expected_date=expected_date, series=series
        )
        self.upsert_delivery_records(records)
        return records

    def upsert_delivery_records(
        self, records: Iterable[Mapping[str, Any]] | Mapping[str, Any]
    ) -> int:
        items = [records] if isinstance(records, Mapping) else list(records)
        if not items:
            return 0
        rows: list[tuple[Any, ...]] = []
        for record in items:
            canonical_id = str(record["canonical_id"]).strip().upper()
            symbol = str(record.get("symbol") or canonical_id.split(":", 1)[-1])
            trade_date = _to_date(record["trade_date"])
            rows.append(
                (
                    canonical_id,
                    symbol,
                    trade_date,
                    _to_float(record.get("close")),
                    _to_float(record.get("traded_qty")),
                    _to_float(record.get("deliverable_qty")),
                    _to_float(record.get("delivery_pct")),
                    _to_float(record.get("turnover_cr")),
                )
            )
        with self._lock, self._connect() as con:
            con.executemany(self._DELIVERY_UPSERT, rows)
        return len(rows)

    def get_delivery_spikes(
        self,
        min_spike: float = 1.5,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        """Return latest delivery spikes versus a trailing 20-session baseline."""
        if limit <= 0:
            return []
        sql = """
        WITH baseline AS (
            SELECT
                canonical_id,
                symbol,
                trade_date,
                close,
                traded_qty,
                deliverable_qty,
                delivery_pct,
                turnover_cr,
                AVG(delivery_pct) OVER (
                    PARTITION BY canonical_id
                    ORDER BY trade_date
                    ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING
                ) AS avg_20d_delivery_pct,
                ROW_NUMBER() OVER (
                    PARTITION BY canonical_id
                    ORDER BY trade_date DESC
                ) AS rn
            FROM india_delivery_flow
        ),
        latest AS (
            SELECT *
            FROM baseline
            WHERE rn = 1
              AND avg_20d_delivery_pct IS NOT NULL
              AND avg_20d_delivery_pct > 0
        )
        SELECT
            canonical_id,
            symbol,
            trade_date,
            close,
            traded_qty,
            deliverable_qty,
            delivery_pct,
            avg_20d_delivery_pct,
            delivery_pct / avg_20d_delivery_pct AS spike_ratio,
            turnover_cr
        FROM latest
        WHERE delivery_pct / avg_20d_delivery_pct >= ?
        ORDER BY spike_ratio DESC, turnover_cr DESC
        LIMIT ?
        """
        with self._lock, self._connect() as con:
            fetched = con.execute(sql, [float(min_spike), int(limit)]).fetchall()
        results: list[dict[str, Any]] = []
        for row in fetched:
            results.append(
                {
                    "canonical_id": row[0],
                    "symbol": row[1],
                    "trade_date": row[2].isoformat()
                    if isinstance(row[2], date)
                    else str(row[2]),
                    "close": float(row[3]),
                    "traded_qty": float(row[4]),
                    "deliverable_qty": float(row[5]),
                    "delivery_pct": float(row[6]),
                    "avg_20d_delivery_pct": float(row[7]),
                    "spike_ratio": float(row[8]),
                    "turnover_cr": float(row[9]),
                    "is_spike": float(row[8]) >= float(min_spike),
                }
            )
        return results

    # ------------------------------------------------------------------
    # FII / DII
    # ------------------------------------------------------------------

    def upsert_fii_dii(
        self, records: Iterable[Mapping[str, Any]] | Mapping[str, Any]
    ) -> int:
        items = [records] if isinstance(records, Mapping) else list(records)
        if not items:
            return 0
        rows: list[tuple[Any, ...]] = []
        for record in items:
            trade_date = _to_date(
                record.get("trade_date") or record.get("date") or date.today()
            )
            rows.append(
                (
                    trade_date,
                    _to_float(record.get("fii_net_cr")),
                    _to_float(record.get("dii_net_cr")),
                    _optional_float(record.get("fii_buy_cr")),
                    _optional_float(record.get("fii_sell_cr")),
                    _optional_float(record.get("dii_buy_cr")),
                    _optional_float(record.get("dii_sell_cr")),
                    str(record.get("source") or "nse"),
                )
            )
        with self._lock, self._connect() as con:
            con.executemany(self._FII_DII_UPSERT, rows)
        return len(rows)

    def get_fii_dii_history(self, days: int = 20) -> list[dict[str, Any]]:
        if days <= 0:
            return []
        sql = """
        SELECT
            trade_date,
            fii_net_cr,
            dii_net_cr,
            fii_buy_cr,
            fii_sell_cr,
            dii_buy_cr,
            dii_sell_cr,
            source
        FROM india_fii_dii
        ORDER BY trade_date DESC
        LIMIT ?
        """
        with self._lock, self._connect() as con:
            fetched = con.execute(sql, [int(days)]).fetchall()
        results = [
            {
                "trade_date": row[0].isoformat()
                if isinstance(row[0], date)
                else str(row[0]),
                "fii_net_cr": float(row[1]),
                "dii_net_cr": float(row[2]),
                "fii_buy_cr": None if row[3] is None else float(row[3]),
                "fii_sell_cr": None if row[4] is None else float(row[4]),
                "dii_buy_cr": None if row[5] is None else float(row[5]),
                "dii_sell_cr": None if row[6] is None else float(row[6]),
                "source": row[7],
            }
            for row in fetched
        ]
        results.reverse()
        return results

    @staticmethod
    def _parse_fii_dii_payload(payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, list):
            return []
        by_date: dict[date, dict[str, Any]] = {}
        for item in payload:
            if not isinstance(item, dict):
                continue
            category = str(item.get("category") or "").strip().upper()
            try:
                trade_date = _to_date(item.get("date"))
            except ValueError:
                continue
            bucket = by_date.setdefault(
                trade_date,
                {
                    "trade_date": trade_date,
                    "fii_net_cr": 0.0,
                    "dii_net_cr": 0.0,
                    "fii_buy_cr": None,
                    "fii_sell_cr": None,
                    "dii_buy_cr": None,
                    "dii_sell_cr": None,
                    "source": "nse",
                },
            )
            is_fii = "FII" in category or "FPI" in category
            is_dii = "DII" in category
            if not is_fii and not is_dii:
                continue
            net = _to_float(item.get("netValue"))
            buy = _optional_float(item.get("buyValue"))
            sell = _optional_float(item.get("sellValue"))
            if is_fii:
                bucket["fii_net_cr"] = net
                bucket["fii_buy_cr"] = buy
                bucket["fii_sell_cr"] = sell
            else:
                bucket["dii_net_cr"] = net
                bucket["dii_buy_cr"] = buy
                bucket["dii_sell_cr"] = sell
        return [by_date[key] for key in sorted(by_date)]

    async def refresh_fii_dii(self, days: int = 20) -> list[dict[str, Any]]:
        """Fetch NSE FII/DII activity, falling back to cached DuckDB rows."""
        try:
            async with httpx.AsyncClient(
                timeout=10.0, follow_redirects=True, headers=NSE_HEADERS
            ) as client:
                await client.get(NSE_HOME_URL, headers=NSE_HEADERS)
                response = await client.get(_NSE_FII_DII_URL, headers=NSE_HEADERS)
                response.raise_for_status()
                parsed = self._parse_fii_dii_payload(response.json())
            if parsed:
                self.upsert_fii_dii(parsed)
                self.last_fii_dii_source = "nse"
            else:
                self.last_fii_dii_source = "cache"
        except Exception:  # noqa: BLE001 - NSE outage must serve the local cache
            self.last_fii_dii_source = "cache"
        return self.get_fii_dii_history(days)

    async def fetch_fii_dii(self, days: int = 20) -> list[dict[str, Any]]:
        """Alias for :meth:`refresh_fii_dii`."""
        return await self.refresh_fii_dii(days)


__all__ = [
    "DeliveryFlowItem",
    "FiiDiiDay",
    "IndiaEquityFlowService",
    "StaleBhavcopyDateError",
    "parse_sec_bhavdata_full",
]

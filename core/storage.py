"""DuckDB 2.0.1 LTS market lake (embedded database + partitioned Parquet).

Concurrency contract:
- Never use the global ``duckdb.sql()`` helper.
- Every operation opens an explicit per-operation ``duckdb.connect()`` context
  and closes it deterministically in a ``finally`` block.
- A process-local re-entrant lock serializes connections so concurrent FastAPI
  threads never race on the single-writer DuckDB file or hit lock conflicts.
"""

from __future__ import annotations

import glob as stdlib_glob
import json
import re
import threading
import uuid
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from core.config import Settings, get_settings
from core.contracts import CatalystEvent, FundamentalSnapshot, OHLCVBar

_DATASET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_PARTITION_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_=.-]+$")
_PATTERN_RE = re.compile(r"^[A-Za-z0-9_=./*?\[\]-]+$")
_BUCKET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_SECRET_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_BARS_UPSERT_SQL = """
INSERT INTO ohlcv_bars (
    canonical_id, timeframe, timestamp, open, high, low, close, volume,
    vwap, open_interest, turnover, source
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (canonical_id, timeframe, timestamp) DO UPDATE SET
    open = excluded.open,
    high = excluded.high,
    low = excluded.low,
    close = excluded.close,
    volume = excluded.volume,
    vwap = excluded.vwap,
    open_interest = excluded.open_interest,
    turnover = excluded.turnover,
    source = excluded.source,
    ingested_at = now()
"""

_CATALYST_UPSERT_SQL = """
INSERT INTO catalysts (
    id, canonical_ids, category, title, summary, occurred_at, source, source_url, payload
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS JSON))
ON CONFLICT (id) DO UPDATE SET
    canonical_ids = excluded.canonical_ids,
    category = excluded.category,
    title = excluded.title,
    summary = excluded.summary,
    occurred_at = excluded.occurred_at,
    source = excluded.source,
    source_url = excluded.source_url,
    payload = excluded.payload,
    ingested_at = now()
"""

_FUNDAMENTALS_UPSERT_SQL = """
INSERT INTO fundamentals (
    canonical_id, as_of, period, metrics, source
) VALUES (?, ?, ?, CAST(? AS JSON), ?)
ON CONFLICT (canonical_id, as_of) DO UPDATE SET
    period = excluded.period,
    metrics = excluded.metrics,
    source = excluded.source,
    ingested_at = now()
"""

_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS ohlcv_bars (
        canonical_id VARCHAR NOT NULL,
        timeframe VARCHAR NOT NULL,
        timestamp TIMESTAMPTZ NOT NULL,
        open DOUBLE NOT NULL,
        high DOUBLE NOT NULL,
        low DOUBLE NOT NULL,
        close DOUBLE NOT NULL,
        volume DOUBLE NOT NULL DEFAULT 0,
        vwap DOUBLE,
        open_interest DOUBLE,
        turnover DOUBLE,
        source VARCHAR,
        ingested_at TIMESTAMPTZ NOT NULL DEFAULT current_timestamp,
        PRIMARY KEY (canonical_id, timeframe, timestamp)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS catalysts (
        id VARCHAR PRIMARY KEY,
        canonical_ids VARCHAR[] NOT NULL,
        category VARCHAR NOT NULL,
        title VARCHAR NOT NULL DEFAULT '',
        summary VARCHAR,
        occurred_at TIMESTAMPTZ NOT NULL,
        source VARCHAR,
        source_url VARCHAR,
        payload VARIANT NOT NULL,
        ingested_at TIMESTAMPTZ NOT NULL DEFAULT current_timestamp
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fundamentals (
        canonical_id VARCHAR NOT NULL,
        as_of TIMESTAMPTZ NOT NULL,
        period VARCHAR,
        metrics VARIANT NOT NULL,
        source VARCHAR,
        ingested_at TIMESTAMPTZ NOT NULL DEFAULT current_timestamp,
        PRIMARY KEY (canonical_id, as_of)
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


def _validate_dataset(dataset: str) -> str:
    if not isinstance(dataset, str) or not _DATASET_RE.fullmatch(dataset):
        raise ValueError(f"Invalid dataset name: {dataset!r}")
    return dataset


def _validate_partition_key(partition_key: str) -> tuple[str, ...]:
    if not isinstance(partition_key, str) or not partition_key.strip():
        raise ValueError("partition_key must be a non-empty relative path")
    normalized = partition_key.replace("\\", "/").strip("/")
    if not normalized:
        raise ValueError("partition_key must be a non-empty relative path")
    segments = normalized.split("/")
    for segment in segments:
        if segment in {"", ".", ".."} or not _PARTITION_SEGMENT_RE.fullmatch(segment):
            raise ValueError(f"Invalid partition_key segment: {segment!r}")
    return tuple(segments)


def _validate_pattern(pattern: str) -> str:
    if not isinstance(pattern, str) or not pattern:
        raise ValueError("pattern must be a non-empty relative glob")
    normalized = pattern.replace("\\", "/")
    if normalized.startswith("/") or ":" in normalized:
        raise ValueError("pattern must be a relative glob")
    if not _PATTERN_RE.fullmatch(normalized):
        raise ValueError(f"Invalid glob pattern: {pattern!r}")
    segments = normalized.split("/")
    if any(segment in {"", ".."} for segment in segments):
        raise ValueError(f"Invalid glob pattern: {pattern!r}")
    return normalized


class MarketStore:
    """Embedded DuckDB + Parquet lake for market data and catalyst records."""

    def __init__(
        self,
        settings: Settings | str | Path | None = None,
        *,
        data_dir: str | Path | None = None,
    ) -> None:
        self.settings = _resolve_settings(settings, data_dir)
        self.data_dir = Path(self.settings.data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "quantloom.duckdb"
        self.parquet_dir = self.data_dir / "parquet"
        self.parquet_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @property
    def duckdb_version(self) -> str:
        return duckdb.__version__

    @property
    def r2_enabled(self) -> bool:
        return self.settings.r2_enabled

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
            for statement in _SCHEMA_STATEMENTS:
                con.execute(statement)

    def close(self) -> None:
        """Release resources.

        Connections are opened and closed per operation, so there is no
        persistent handle to close; this method exists for lifespan symmetry.
        """
        with self._lock:
            return None

    # ------------------------------------------------------------------
    # OHLCV bars
    # ------------------------------------------------------------------

    def upsert_bars(
        self,
        bars: (
            Iterable[OHLCVBar | Mapping[str, Any]]
            | OHLCVBar
            | Mapping[str, Any]
            | pd.DataFrame
        ),
    ) -> int:
        """Upsert normalized bars on ``(canonical_id, timeframe, timestamp)``."""
        if isinstance(bars, (OHLCVBar, Mapping)):
            items: Iterable[Any] = [bars]
        elif isinstance(bars, pd.DataFrame):
            items = bars.to_dict(orient="records")
        else:
            items = bars
        rows: list[tuple[Any, ...]] = []
        for item in items:
            bar = item if isinstance(item, OHLCVBar) else OHLCVBar.model_validate(item)
            rows.append(
                (
                    bar.canonical_id,
                    bar.timeframe,
                    bar.timestamp,
                    bar.open,
                    bar.high,
                    bar.low,
                    bar.close,
                    bar.volume,
                    bar.vwap,
                    bar.open_interest,
                    bar.turnover,
                    bar.source,
                )
            )
        if not rows:
            return 0
        with self._lock, self._connect() as con:
            con.executemany(_BARS_UPSERT_SQL, rows)
        return len(rows)

    def get_bars_cache_timestamp(
        self, canonical_id: str, timeframe: str
    ) -> datetime | None:
        """Return the latest DuckDB ingestion time for cached bars, if any."""
        with self._lock, self._connect() as con:
            row = con.execute(
                "SELECT MAX(ingested_at) FROM ohlcv_bars "
                "WHERE canonical_id = ? AND timeframe = ?",
                [canonical_id, timeframe],
            ).fetchone()
        if row is None or row[0] is None:
            return None
        value = row[0]
        return _to_utc(value) if isinstance(value, datetime) else None

    def get_bars(
        self,
        canonical_id: str,
        timeframe: str,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int | None = None,
    ) -> list[OHLCVBar]:
        """Return bars in ascending timestamp order with optional bounds/limit."""
        if limit is not None and limit <= 0:
            return []
        sql = (
            "SELECT canonical_id, timeframe, timestamp, open, high, low, close, "
            "volume, vwap, open_interest, turnover, source "
            "FROM ohlcv_bars WHERE canonical_id = ? AND timeframe = ?"
        )
        params: list[Any] = [canonical_id, timeframe]
        if start is not None:
            sql += " AND timestamp >= ?"
            params.append(_to_utc(start))
        if end is not None:
            sql += " AND timestamp <= ?"
            params.append(_to_utc(end))
        sql += " ORDER BY timestamp ASC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))

        with self._lock, self._connect() as con:
            fetched = con.execute(sql, params).fetchall()

        return [
            OHLCVBar(
                canonical_id=row[0],
                timeframe=row[1],
                timestamp=row[2],
                open=row[3],
                high=row[4],
                low=row[5],
                close=row[6],
                volume=row[7],
                vwap=row[8],
                open_interest=row[9],
                turnover=row[10],
                source=row[11],
            )
            for row in fetched
        ]

    # ------------------------------------------------------------------
    # Catalysts (native DuckDB 2.0 VARIANT payload)
    # ------------------------------------------------------------------

    def upsert_catalyst(self, event: CatalystEvent | Mapping[str, Any]) -> str:
        catalyst = (
            event if isinstance(event, CatalystEvent) else CatalystEvent.model_validate(event)
        )
        payload_json = json.dumps(
            catalyst.payload, ensure_ascii=False, separators=(",", ":"), default=str
        )
        with self._lock, self._connect() as con:
            con.execute(
                _CATALYST_UPSERT_SQL,
                [
                    catalyst.id,
                    catalyst.canonical_ids,
                    catalyst.category,
                    catalyst.title,
                    catalyst.summary,
                    catalyst.occurred_at,
                    catalyst.source,
                    catalyst.source_url,
                    payload_json,
                ],
            )
        return catalyst.id

    def upsert_catalysts(
        self,
        events: Iterable[CatalystEvent | Mapping[str, Any]],
    ) -> list[str]:
        """Upsert many catalysts in one transaction, deduplicated by id.

        A single connection/transaction avoids thousands of per-row commits
        during macro feed refreshes while keeping the explicit-connection
        concurrency contract.
        """
        batch: dict[str, CatalystEvent] = {}
        for event in events:
            catalyst = (
                event
                if isinstance(event, CatalystEvent)
                else CatalystEvent.model_validate(event)
            )
            batch[catalyst.id] = catalyst
        if not batch:
            return []
        rows = [
            (
                catalyst.id,
                catalyst.canonical_ids,
                catalyst.category,
                catalyst.title,
                catalyst.summary,
                catalyst.occurred_at,
                catalyst.source,
                catalyst.source_url,
                json.dumps(
                    catalyst.payload,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    default=str,
                ),
            )
            for catalyst in batch.values()
        ]
        with self._lock, self._connect() as con:
            con.execute("BEGIN TRANSACTION")
            try:
                con.executemany(_CATALYST_UPSERT_SQL, rows)
            except Exception:
                con.execute("ROLLBACK")
                raise
            con.execute("COMMIT")
        return list(batch)

    def query_catalysts(
        self,
        canonical_id: str | None = None,
        category: str | None = None,
        limit: int = 50,
        *,
        q: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query catalysts with parameterized filters and VARIANT extraction."""
        if limit <= 0:
            return []
        sql = (
            "SELECT id, canonical_ids, category, title, summary, occurred_at, "
            "source, source_url, payload, "
            "variant_extract_string(payload, 'category') AS payload_category, "
            "variant_extract_string(payload, 'headline') AS payload_headline "
            "FROM catalysts WHERE 1 = 1"
        )
        params: list[Any] = []
        if canonical_id is not None:
            sql += " AND list_contains(canonical_ids, ?)"
            params.append(canonical_id)
        if category is not None:
            sql += " AND category = ?"
            params.append(category)
        if q is not None and q.strip():
            escaped = (
                q.strip()
                .lower()
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            like = f"%{escaped}%"
            sql += (
                " AND (lower(title) LIKE ? ESCAPE '\\'"
                " OR lower(COALESCE(summary, '')) LIKE ? ESCAPE '\\'"
                " OR lower(array_to_string(canonical_ids, ' ')) LIKE ? ESCAPE '\\')"
            )
            params.extend([like, like, like])
        sql += " ORDER BY occurred_at DESC, id ASC LIMIT ?"
        params.append(int(limit))

        with self._lock, self._connect() as con:
            fetched = con.execute(sql, params).fetchall()

        results: list[dict[str, Any]] = []
        for row in fetched:
            payload = row[8]
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except json.JSONDecodeError:
                    pass
            results.append(
                {
                    "id": row[0],
                    "canonical_ids": list(row[1]) if row[1] is not None else [],
                    "category": row[2],
                    "title": row[3],
                    "summary": row[4],
                    "occurred_at": _iso_utc(row[5]),
                    "source": row[6],
                    "source_url": row[7],
                    "payload": payload,
                    "payload_category": row[9],
                    "payload_headline": row[10],
                }
            )
        return results

    def extract_catalyst_field(self, catalyst_id: str, field_path: str) -> str | None:
        """Safely extract a (possibly nested) VARIANT field as text.

        ``field_path`` is a dot-separated path such as ``"filing.subject"``.
        Every path segment is bound as a SQL parameter, never interpolated.
        """
        if not isinstance(field_path, str) or not field_path.strip():
            raise ValueError("field_path must be a non-empty dot-separated path")
        segments = field_path.split(".")
        if any(not segment for segment in segments):
            raise ValueError("field_path must not contain empty segments")

        params: list[Any] = []
        expression = "payload"
        for segment in segments[:-1]:
            expression = f"variant_extract({expression}, ?)"
            params.append(segment)
        sql = (
            f"SELECT variant_extract_string({expression}, ?) AS value "
            "FROM catalysts WHERE id = ?"
        )
        params.append(segments[-1])
        params.append(catalyst_id)

        with self._lock, self._connect() as con:
            row = con.execute(sql, params).fetchone()
        if row is None:
            return None
        return row[0]

    # ------------------------------------------------------------------
    # Fundamentals (native DuckDB 2.0 VARIANT metrics)
    # ------------------------------------------------------------------

    def upsert_fundamentals(
        self, snapshot: FundamentalSnapshot | Mapping[str, Any]
    ) -> None:
        record = (
            snapshot
            if isinstance(snapshot, FundamentalSnapshot)
            else FundamentalSnapshot.model_validate(snapshot)
        )
        metrics_json = json.dumps(
            record.metrics, ensure_ascii=False, separators=(",", ":"), default=str
        )
        with self._lock, self._connect() as con:
            con.execute(
                _FUNDAMENTALS_UPSERT_SQL,
                [
                    record.canonical_id,
                    record.as_of,
                    record.period,
                    metrics_json,
                    record.source,
                ],
            )

    def get_fundamentals(self, canonical_id: str, limit: int = 10) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        sql = (
            "SELECT canonical_id, as_of, period, metrics, source "
            "FROM fundamentals WHERE canonical_id = ? "
            "ORDER BY as_of DESC LIMIT ?"
        )
        with self._lock, self._connect() as con:
            fetched = con.execute(sql, [canonical_id, int(limit)]).fetchall()
        results: list[dict[str, Any]] = []
        for row in fetched:
            metrics = row[3]
            if isinstance(metrics, str):
                try:
                    metrics = json.loads(metrics)
                except json.JSONDecodeError:
                    pass
            results.append(
                {
                    "canonical_id": row[0],
                    "as_of": _iso_utc(row[1]),
                    "period": row[2],
                    "metrics": metrics,
                    "source": row[4],
                }
            )
        return results

    # ------------------------------------------------------------------
    # Parquet lake (local filesystem or Cloudflare R2 via DuckDB httpfs)
    # ------------------------------------------------------------------

    def write_parquet_partition(
        self, dataset: str, partition_key: str, df: pd.DataFrame
    ) -> Path:
        """Write a DataFrame as a Parquet part file under ``{dataset}/{partition_key}``."""
        safe_dataset = _validate_dataset(dataset)
        segments = _validate_partition_key(partition_key)
        target_dir = self.parquet_dir.joinpath(safe_dataset, *segments)
        parquet_root = self.parquet_dir.resolve()
        resolved_target = target_dir.resolve()
        if not resolved_target.is_relative_to(parquet_root):
            raise ValueError("partition path escapes the Parquet lake root")
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / f"part-{uuid.uuid4().hex}.parquet"
        frame = df if isinstance(df, pd.DataFrame) else pd.DataFrame(df)
        frame.to_parquet(path, index=False, engine="pyarrow")
        return path

    def build_r2_uri(self, dataset: str, pattern: str = "**/*.parquet") -> str:
        """Build an ``r2://`` Parquet URI for the configured bucket."""
        safe_dataset = _validate_dataset(dataset)
        safe_pattern = _validate_pattern(pattern)
        if not self.settings.r2_enabled:
            raise ValueError("Cloudflare R2 is not configured")
        bucket = self.settings.r2_bucket or ""
        if not _BUCKET_RE.fullmatch(bucket):
            raise ValueError("Invalid Cloudflare R2 bucket name")
        return f"r2://{bucket}/{safe_dataset}/{safe_pattern}"

    def build_r2_secret_sql(self, secret_name: str = "quantloom_r2") -> str:
        """Build the DuckDB 2.0 R2 secret statement with safely quoted literals.

        Callers must never log the returned SQL because it contains credentials.
        """
        if not self.settings.r2_enabled:
            raise ValueError("Cloudflare R2 is not configured")
        if not _SECRET_NAME_RE.fullmatch(secret_name):
            raise ValueError("Invalid secret name")

        def quote(value: str) -> str:
            return "'" + value.replace("'", "''") + "'"

        access_key = quote(self.settings.r2_access_key_id or "")
        secret = quote(self.settings.r2_secret_access_key or "")
        account_id = quote(self.settings.r2_account_id or "")
        return (
            f"CREATE OR REPLACE SECRET {secret_name} ("
            f"TYPE r2, KEY_ID {access_key}, SECRET {secret}, ACCOUNT_ID {account_id})"
        )

    def read_parquet_glob(self, dataset: str, pattern: str = "**/*.parquet") -> pd.DataFrame:
        """Read a Parquet dataset from local disk or Cloudflare R2 into a DataFrame."""
        safe_dataset = _validate_dataset(dataset)
        safe_pattern = _validate_pattern(pattern)

        if self.settings.r2_enabled:
            uri = self.build_r2_uri(safe_dataset, safe_pattern)
            con = duckdb.connect()
            try:
                con.execute("LOAD httpfs")
                con.execute(self.build_r2_secret_sql())
                return con.execute(
                    "SELECT * FROM read_parquet(?, union_by_name=true)", [uri]
                ).df()
            except Exception:
                # Never include the secret SQL or credentials in the surfaced error.
                raise RuntimeError(
                    "Failed to read Parquet dataset from Cloudflare R2."
                ) from None
            finally:
                con.close()

        glob_path = (
            (self.parquet_dir / safe_dataset).as_posix().rstrip("/") + "/" + safe_pattern
        )
        with self._lock:
            if not stdlib_glob.glob(glob_path, recursive=True):
                return pd.DataFrame()
            con = duckdb.connect()
            try:
                return con.execute(
                    "SELECT * FROM read_parquet(?, union_by_name=true)", [glob_path]
                ).df()
            finally:
                con.close()

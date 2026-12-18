"""Partitioned Parquet archive for intraday NSE option-chain snapshots."""

from __future__ import annotations

import re
import threading
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from core.config import Settings
from core.contracts import OptionContractSnapshot
from core.storage import MarketStore

_SAFE_RE = re.compile(r"[^A-Z0-9]+")
_IST = ZoneInfo("Asia/Kolkata")


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso_utc(value: datetime) -> str:
    return _to_utc(value).isoformat().replace("+00:00", "Z")


def _trade_date(value: datetime) -> date:
    return _to_utc(value).astimezone(_IST).date()


def _safe_underlying(underlying: str) -> str:
    normalized = _SAFE_RE.sub("_", str(underlying).strip().upper()).strip("_")
    return normalized or "UNKNOWN"


def _clean_scalar(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        return text or None
    return value


class FnOSnapshotStore:
    """Write and read option-chain snapshots as one Parquet file per day.

    Local layout::

        {data_dir}/parquet/fno/{underlying_safe}/{YYYY-MM-DD}.parquet

    In public mode reads transparently fall back to :class:`MarketStore` so the
    same component can serve DuckDB/R2-backed Parquet from an edge deployment.
    """

    def __init__(
        self,
        store: MarketStore | Settings | str | Path | None = None,
        *,
        data_dir: str | Path | None = None,
        min_interval_sec: int = 300,
    ) -> None:
        if isinstance(store, MarketStore):
            self.store: MarketStore | None = store
            self.settings = store.settings
        elif isinstance(store, Settings):
            self.store = None
            self.settings = store
        elif store is not None:
            self.store = None
            self.settings = Settings(_env_file=None, data_dir=Path(store))
        elif data_dir is not None:
            self.store = None
            self.settings = Settings(_env_file=None, data_dir=Path(data_dir))
        else:
            self.store = None
            self.settings = Settings(_env_file=None, data_dir=Path("data"))

        self.data_dir = Path(self.settings.data_dir)
        self.root = self.data_dir / "parquet" / "fno"
        self.root.mkdir(parents=True, exist_ok=True)
        self.min_interval_sec = max(0, int(min_interval_sec))
        self._lock = threading.RLock()
        self.last_snapshot_spot: float | None = None

    # ------------------------------------------------------------------
    # Paths / helpers
    # ------------------------------------------------------------------

    @staticmethod
    def safe_underlying(underlying: str) -> str:
        return _safe_underlying(underlying)

    def underlying_dir(self, underlying: str) -> Path:
        return self.root / _safe_underlying(underlying)

    def snapshot_path(self, underlying: str, trade_date: date) -> Path:
        return self.underlying_dir(underlying) / f"{trade_date.isoformat()}.parquet"

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------

    def save_snapshot(
        self,
        underlying: str,
        expiry: str,
        snapshot_ts: datetime,
        contracts: list[OptionContractSnapshot],
        min_interval_sec: int = 300,
        *,
        spot: float | None = None,
    ) -> bool:
        """Append a snapshot unless the latest write is inside the dedup window."""
        if not contracts:
            return False

        moment = _to_utc(snapshot_ts)
        trade_date = _trade_date(moment)
        path = self.snapshot_path(underlying, trade_date)
        interval = max(0, int(min_interval_sec))

        with self._lock:
            existing = self._read_local(path)
            if not existing.empty and "snapshot_ts" in existing.columns:
                timestamps = pd.to_datetime(existing["snapshot_ts"], utc=True, errors="coerce")
                latest = timestamps.max()
                if pd.notna(latest):
                    latest_dt = latest.to_pydatetime()
                    if abs((moment - latest_dt).total_seconds()) < interval:
                        return False

            records: list[dict[str, Any]] = []
            for contract in contracts:
                record = contract.model_dump(mode="python")
                record["expiry"] = contract.expiry.isoformat()
                record["timestamp"] = _to_utc(contract.timestamp)
                record["snapshot_ts"] = moment
                record["spot"] = float(spot) if spot is not None else None
                records.append(record)

            frame = pd.DataFrame(records)
            combined = frame if existing.empty else pd.concat(
                [existing, frame], ignore_index=True, sort=False
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".parquet.tmp")
            combined.to_parquet(temporary, index=False, engine="pyarrow")
            temporary.replace(path)
        return True

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    @staticmethod
    def _read_local(path: Path) -> pd.DataFrame:
        if not path.exists():
            return pd.DataFrame()
        try:
            return pd.read_parquet(path)
        except (OSError, ValueError):
            return pd.DataFrame()

    def _read_all(self, underlying: str) -> pd.DataFrame:
        directory = self.underlying_dir(underlying)
        frames: list[pd.DataFrame] = []
        if directory.exists():
            for path in sorted(directory.glob("*.parquet")):
                frame = self._read_local(path)
                if not frame.empty:
                    frames.append(frame)
        if frames:
            return pd.concat(frames, ignore_index=True, sort=False)

        if self.store is not None:
            try:
                return self.store.read_parquet_glob(
                    "fno", f"{_safe_underlying(underlying)}/**/*.parquet"
                )
            except Exception:  # noqa: BLE001 - cache read must degrade quietly
                return pd.DataFrame()
        return pd.DataFrame()

    def list_snapshot_timestamps(
        self, underlying: str, trade_date: date
    ) -> list[str]:
        """Return unique snapshot timestamps for one underlying and trade date."""
        path = self.snapshot_path(underlying, trade_date)
        with self._lock:
            frame = self._read_local(path)
        if frame.empty or "snapshot_ts" not in frame.columns:
            return []
        values = pd.to_datetime(frame["snapshot_ts"], utc=True, errors="coerce")
        unique = sorted({value.to_pydatetime() for value in values if pd.notna(value)})
        return [_iso_utc(value) for value in unique]

    def load_latest_snapshot(
        self,
        underlying: str,
        expiry: str | None = None,
    ) -> tuple[list[OptionContractSnapshot], datetime | None]:
        """Load the newest archived snapshot, optionally filtered by expiry."""
        contracts, timestamp, _spot = self.load_latest_snapshot_with_meta(
            underlying, expiry
        )
        return contracts, timestamp

    def load_latest_snapshot_with_meta(
        self,
        underlying: str,
        expiry: str | None = None,
    ) -> tuple[list[OptionContractSnapshot], datetime | None, float | None]:
        """Load the newest snapshot plus its timestamp and underlying spot."""
        with self._lock:
            frame = self._read_all(underlying)
        if frame.empty:
            self.last_snapshot_spot = None
            return [], None, None

        working = frame.copy()
        if expiry and "expiry" in working.columns:
            target = str(expiry).strip()
            working = working[
                working["expiry"].astype(str).str.strip().str.startswith(target)
            ]
        if working.empty:
            self.last_snapshot_spot = None
            return [], None, None

        if "snapshot_ts" not in working.columns:
            timestamp = datetime.now(UTC)
            latest_rows = working
        else:
            stamps = pd.to_datetime(working["snapshot_ts"], utc=True, errors="coerce")
            latest = stamps.max()
            if pd.isna(latest):
                self.last_snapshot_spot = None
                return [], None, None
            timestamp = latest.to_pydatetime()
            latest_rows = working[stamps == latest]

        contracts: list[OptionContractSnapshot] = []
        for record in latest_rows.to_dict(orient="records"):
            cleaned = {
                key: _clean_scalar(value)
                for key, value in record.items()
                if key not in {"snapshot_ts", "spot"}
            }
            try:
                contracts.append(OptionContractSnapshot.model_validate(cleaned))
            except (TypeError, ValueError):
                continue

        spot_value: float | None = None
        if "spot" in latest_rows.columns and not latest_rows.empty:
            raw_spot = latest_rows["spot"].iloc[0]
            if raw_spot is not None and not pd.isna(raw_spot):
                spot_value = float(raw_spot)
        self.last_snapshot_spot = spot_value
        return contracts, timestamp, spot_value


__all__ = ["FnOSnapshotStore"]

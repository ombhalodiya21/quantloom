"""Frozen QuantLoom v3.0 contracts shared by REST, WebSocket, and storage layers.

These Pydantic v2 models implement the envelopes and WebSocket frames defined in
``docs/API_CONTRACTS.md`` plus the domain records persisted by local stores.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

CANONICAL_ID_PATTERN = r"^[A-Z0-9_]+:[A-Z0-9._/-]+$"
CHANNEL_PATTERN = r"^[A-Z0-9_]+:[A-Z0-9._/-]+$"

CanonicalId = Annotated[str, Field(min_length=3, pattern=CANONICAL_ID_PATTERN)]
ChannelName = Annotated[str, Field(min_length=3, pattern=CHANNEL_PATTERN)]


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def _to_utc(value: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC (naive values are treated as UTC)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class AssetClass(StrEnum):
    """Supported asset classes across Indian, US, and global markets."""

    INDIA_EQUITY = "india_equity"
    INDIA_FNO = "india_fno"
    GLOBAL_INDEX = "global_index"
    COMMODITY = "commodity"
    FOREX = "forex"
    US_EQUITY = "us_equity"
    CRYPTO = "crypto"


# ---------------------------------------------------------------------------
# REST envelopes (docs/API_CONTRACTS.md sections 1 & 2)
# ---------------------------------------------------------------------------


class Provenance(BaseModel):
    """Metadata describing origin and freshness of response data."""

    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1)
    tier: Literal["free", "byo_api", "cache"]
    freshness: Literal["live", "delayed", "cached", "stale"]
    fetched_at: datetime = Field(default_factory=utc_now)
    latency_ms: float = Field(ge=0.0)

    @field_validator("fetched_at")
    @classmethod
    def _normalize_fetched_at(cls, value: datetime) -> datetime:
        return _to_utc(value)


class ApiResponse[T](BaseModel):
    """Mandatory success envelope for every data-bearing ``/api/*`` response."""

    model_config = ConfigDict(extra="forbid")

    data: T
    provenance: Provenance
    warnings: list[str] = Field(default_factory=list)


class ApiErrorDetail(BaseModel):
    """Machine-readable error payload."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, pattern=r"^[A-Z][A-Z0-9_]*$")
    message: str = Field(min_length=1)
    retryable: bool


class ApiErrorResponse(BaseModel):
    """Mandatory error envelope for every non-2xx ``/api/*`` JSON response."""

    model_config = ConfigDict(extra="forbid")

    error: ApiErrorDetail


# ---------------------------------------------------------------------------
# Domain records
# ---------------------------------------------------------------------------


class Instrument(BaseModel):
    """Normalized tradable instrument / symbol reference."""

    canonical_id: CanonicalId
    symbol: str = Field(min_length=1)
    venue: str = Field(min_length=1)
    asset_class: AssetClass
    name: str = Field(min_length=1)
    currency: str | None = None
    timezone: str | None = None
    tick_size: float | None = Field(default=None, gt=0)
    lot_size: int | None = Field(default=None, gt=0)
    isin: str | None = None
    sector: str | None = None
    peers: list[str] = Field(default_factory=list)
    active: bool = True


class OHLCVBar(BaseModel):
    """One normalized OHLCV candle.

    Composite identity: ``(canonical_id, timeframe, timestamp)``.
    """

    canonical_id: CanonicalId
    timeframe: str = Field(min_length=1)
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = Field(default=0.0, ge=0.0)
    vwap: float | None = None
    open_interest: float | None = Field(default=None, ge=0.0)
    turnover: float | None = Field(default=None, ge=0.0)
    source: str | None = None

    @field_validator("timestamp")
    @classmethod
    def _normalize_timestamp(cls, value: datetime) -> datetime:
        return _to_utc(value)

    @model_validator(mode="after")
    def _validate_price_bounds(self) -> OHLCVBar:
        if self.high < self.low:
            raise ValueError("high must be greater than or equal to low")
        if not (self.low <= self.open <= self.high):
            raise ValueError("open must lie within [low, high]")
        if not (self.low <= self.close <= self.high):
            raise ValueError("close must lie within [low, high]")
        return self


class OptionContractSnapshot(BaseModel):
    """Point-in-time option-chain contract quote with Greeks."""

    canonical_id: CanonicalId
    underlying: str = Field(min_length=1)
    expiry: date
    strike: float = Field(gt=0)
    option_type: Literal["CE", "PE"]
    ltp: float | None = None
    bid: float | None = None
    ask: float | None = None
    volume: float | None = Field(default=None, ge=0)
    open_interest: float | None = Field(default=None, ge=0)
    iv: float | None = Field(default=None, ge=0)
    delta: float | None = None
    gamma: float | None = None
    theta: float | None = None
    vega: float | None = None
    rho: float | None = None
    # Session change fields normalized by option-chain providers.
    price_change: float | None = None
    oi_change: float | None = None
    timestamp: datetime = Field(default_factory=utc_now)

    @field_validator("timestamp")
    @classmethod
    def _normalize_timestamp(cls, value: datetime) -> datetime:
        return _to_utc(value)


class FundamentalSnapshot(BaseModel):
    """Heterogeneous fundamental metrics snapshot persisted as DuckDB VARIANT."""

    canonical_id: CanonicalId
    as_of: datetime = Field(default_factory=utc_now)
    period: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    source: str | None = None

    @field_validator("as_of")
    @classmethod
    def _normalize_as_of(cls, value: datetime) -> datetime:
        return _to_utc(value)


class CatalystEvent(BaseModel):
    """Filing, news, or macro catalyst event stored with a VARIANT payload."""

    id: str = Field(min_length=1)
    canonical_ids: list[CanonicalId] = Field(default_factory=list)
    category: str = Field(min_length=1)
    title: str = ""
    summary: str | None = None
    occurred_at: datetime = Field(default_factory=utc_now)
    source: str | None = None
    source_url: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("occurred_at")
    @classmethod
    def _normalize_occurred_at(cls, value: datetime) -> datetime:
        return _to_utc(value)


# ---------------------------------------------------------------------------
# Local user-state records (SQLite in local mode / IndexedDB in public mode)
# ---------------------------------------------------------------------------


class WatchlistItem(BaseModel):
    """A symbol pinned in a user's local watchlist."""

    canonical_id: CanonicalId
    symbol: str = ""
    asset_class: AssetClass | None = None
    added_at: datetime = Field(default_factory=utc_now)
    notes: str | None = None

    @field_validator("added_at")
    @classmethod
    def _normalize_added_at(cls, value: datetime) -> datetime:
        return _to_utc(value)


class ChartDrawing(BaseModel):
    """A persisted chart annotation anchored to an instrument."""

    id: str = Field(min_length=1)
    canonical_id: CanonicalId
    kind: str = Field(min_length=1)
    points: list[dict[str, Any]] = Field(default_factory=list)
    style: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("created_at", "updated_at")
    @classmethod
    def _normalize_timestamps(cls, value: datetime) -> datetime:
        return _to_utc(value)


class AlertRule(BaseModel):
    """A user-defined alert rule evaluated against a market channel."""

    id: str = Field(min_length=1)
    canonical_id: CanonicalId
    metric: str = "price"
    operator: Literal["gt", "gte", "lt", "lte", "cross_above", "cross_below"]
    threshold: float
    enabled: bool = True
    note: str | None = None
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("created_at")
    @classmethod
    def _normalize_created_at(cls, value: datetime) -> datetime:
        return _to_utc(value)


class PaperOrder(BaseModel):
    """A simulated paper-trading order."""

    id: str = Field(min_length=1)
    canonical_id: CanonicalId
    side: Literal["buy", "sell"]
    order_type: Literal["market", "limit", "stop", "stop_limit"] = "market"
    quantity: float = Field(gt=0)
    limit_price: float | None = Field(default=None, gt=0)
    status: Literal[
        "pending", "open", "filled", "partially_filled", "cancelled", "rejected"
    ] = "pending"
    avg_fill_price: float | None = Field(default=None, gt=0)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    filled_at: datetime | None = None

    @field_validator("created_at", "updated_at", "filled_at")
    @classmethod
    def _normalize_timestamps(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _to_utc(value)


class JournalEntry(BaseModel):
    """A trading journal note."""

    id: str = Field(min_length=1)
    canonical_id: CanonicalId | None = None
    title: str = ""
    body: str = ""
    tags: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("created_at", "updated_at")
    @classmethod
    def _normalize_timestamps(cls, value: datetime) -> datetime:
        return _to_utc(value)


# ---------------------------------------------------------------------------
# WebSocket /ws/market protocol (docs/API_CONTRACTS.md section 3)
# ---------------------------------------------------------------------------


class WsClientMessage(BaseModel):
    """Client -> server JSON frame for ``/ws/market``."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["subscribe", "unsubscribe", "ping"]
    channels: list[Annotated[str, Field(min_length=1)]]

    @model_validator(mode="after")
    def _validate_channels_for_op(self) -> WsClientMessage:
        if self.op in {"subscribe", "unsubscribe"} and not self.channels:
            raise ValueError(f"{self.op} requires a non-empty channels array")
        if self.op == "ping" and self.channels:
            raise ValueError("ping frames must send an empty channels array")
        return self


class WsServerMessage(BaseModel):
    """Server -> client JSON frame for ``/ws/market`` (all four keys always present)."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["tick", "alert", "pong", "error"]
    channel: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
    ts: datetime = Field(default_factory=utc_now)

    @field_validator("ts")
    @classmethod
    def _normalize_ts(cls, value: datetime) -> datetime:
        return _to_utc(value)

    def to_frame(self) -> str:
        """Serialize to a compact UTF-8 JSON text frame."""
        return self.model_dump_json()

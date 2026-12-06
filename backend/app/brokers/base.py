from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..schemas import OrderBookSnapshot


class BrokerError(RuntimeError):
    """Base error raised by QuantLoom live/sandbox broker adapters."""


class BrokerAuthError(BrokerError):
    """Raised when broker authentication, signing, or 2FA/TOTP/MPIN fails."""


class BrokerTimeoutError(BrokerError):
    """Raised when a broker request times out or fails reconciliation."""


class StaticIpMismatchError(BrokerError):
    """Raised when server public IPv4 does not match the SEBI whitelisted static IP."""


class RateLimitExceededError(BrokerError):
    """Raised when a broker order rate limit cannot be satisfied cleanly."""


class BrokerBalance(BaseModel):
    asset: str
    free: float
    locked: float = 0.0
    total: float


class BrokerPosition(BaseModel):
    symbol: str
    side: Literal["LONG", "SHORT"]
    qty: float
    avg_entry_price: float
    mark_price: float | None = None
    unrealized_pnl: float = 0.0
    product: str = "SPOT"
    exchange_segment: str = "SPOT"


class BrokerOrderRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=40)
    side: Literal["BUY", "SELL"]
    order_type: str = Field(default="MARKET")
    qty: float = Field(..., gt=0.0)
    price: float | None = Field(default=None, gt=0.0)
    trigger_price: float | None = Field(default=None, gt=0.0)
    product: str = Field(default="CNC")  # SPOT | CNC | MIS | NRML
    exchange_segment: str = Field(default="nse_cm")
    validity: str = Field(default="DAY")
    client_order_id: str | None = None
    disclosed_qty: float = 0.0
    amo: str = "NO"
    algo_id: str | None = None
    mpp_pct: float | None = None
    reference_price: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class BrokerOrderModifyRequest(BaseModel):
    symbol: str | None = None
    qty: float | None = Field(default=None, gt=0.0)
    price: float | None = Field(default=None, gt=0.0)
    trigger_price: float | None = Field(default=None, gt=0.0)
    order_type: str | None = None
    validity: str = "DAY"


class BrokerOrderResult(BaseModel):
    broker: str
    order_id: str
    client_order_id: str | None = None
    symbol: str
    side: Literal["BUY", "SELL"]
    order_type: str
    status: str  # OPEN | FILLED | PARTIALLY_FILLED | CANCELLED | REJECTED | UNKNOWN
    qty: float
    filled_qty: float = 0.0
    avg_fill_price: float | None = None
    message: str = ""
    raw: dict[str, Any] = Field(default_factory=dict)


class BrokerHealth(BaseModel):
    broker: str
    connected: bool
    environment: str
    latency_ms: float | None = None
    static_ip_verified: bool | None = None
    public_ip: str | None = None
    message: str = ""
    checked_at: datetime


class BaseBroker(ABC):
    """Strict unified contract for QuantLoom live and sandbox broker adapters."""

    broker_id: str = "base"
    display_name: str = "Base Broker"
    supported_asset_classes: tuple[str, ...] = ()

    @abstractmethod
    async def connect(self) -> BrokerHealth:
        """Authenticate, verify prerequisites, and establish broker connectivity."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Close open HTTP/WebSocket sessions and clear runtime handles."""

    @abstractmethod
    async def get_balances(self) -> list[BrokerBalance]:
        """Return available cash/asset balances."""

    @abstractmethod
    async def get_positions(self) -> list[BrokerPosition]:
        """Return open positions."""

    @abstractmethod
    async def place_order(self, order: BrokerOrderRequest) -> BrokerOrderResult:
        """Submit an order to the broker."""

    @abstractmethod
    async def modify_order(
        self,
        order_id: str,
        changes: BrokerOrderModifyRequest,
    ) -> BrokerOrderResult:
        """Modify a working order."""

    @abstractmethod
    async def cancel_order(
        self,
        order_id: str,
        symbol: str | None = None,
    ) -> BrokerOrderResult:
        """Cancel a working order."""

    @abstractmethod
    async def get_order_book(
        self,
        symbol: str,
        depth: int = 10,
    ) -> OrderBookSnapshot:
        """Fetch top-of-book depth bids/asks for the requested symbol."""

    @abstractmethod
    async def health_check(self) -> BrokerHealth:
        """Return connectivity, server-time/session status, and latency."""

    async def quantize_order(
        self,
        order: BrokerOrderRequest,
        *,
        reference_price: float | None = None,
    ) -> BrokerOrderRequest:
        """Normalize order quantities/prices against exchange filters before risk checks."""
        _ = reference_price
        return order

    async def get_open_orders(self) -> list[BrokerOrderResult]:
        """Return currently working open orders at the venue."""
        return []

    async def get_order_by_client_id(
        self,
        client_order_id: str,
        symbol: str | None = None,
    ) -> BrokerOrderResult | None:
        """Resolve an ambiguous order submission via deterministic client_order_id."""
        _ = symbol
        for order in await self.get_open_orders():
            if order.client_order_id == client_order_id:
                return order
        return None

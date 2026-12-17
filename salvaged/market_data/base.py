from abc import ABC, abstractmethod
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field


def normalize_utc_timestamp(
    raw: int | float | str,
    *,
    default_tz: str = "UTC",
) -> int:
    """Normalize numeric s/ms epochs or naive/aware ISO strings to UTC Unix epoch seconds."""
    if isinstance(raw, int | float):
        val = int(raw)
        return val // 1000 if val >= 10_000_000_000 else val

    text = str(raw).strip()
    if text.replace(".", "", 1).isdigit():
        num = int(float(text))
        return num // 1000 if num >= 10_000_000_000 else num

    iso = text.replace("Z", "+00:00")
    dt = datetime.fromisoformat(iso)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(default_tz))
    return int(dt.astimezone(UTC).timestamp())


class ProviderNotConfiguredError(RuntimeError):
    """Raised when a BYOK market data provider lacks required credentials."""


class ProviderRateLimitError(RuntimeError):
    """Raised when an upstream market data API exhausts rate-limit retries."""


class OHLCVBar(BaseModel):
    timestamp: int = Field(description="Unix epoch timestamp in seconds")
    open: float
    high: float
    low: float
    close: float
    volume: float = Field(ge=0.0)


class LiveTick(BaseModel):
    symbol: str
    price: float
    bid: float | None = None
    ask: float | None = None
    change_pct: float = 0.0
    timestamp: int = Field(description="Unix epoch timestamp in seconds")
    source: str


class ProviderStatus(BaseModel):
    provider: str
    label: str
    configured: bool
    badge: str | None = None


class MarketDataProvider(ABC):
    """Unified interface for historical OHLCV bars and real-time market ticks."""

    name: str
    label: str

    def is_configured(self) -> bool:
        return True

    def status_badge(self) -> str | None:
        return None

    def status(self) -> ProviderStatus:
        return ProviderStatus(
            provider=self.name,
            label=self.label,
            configured=self.is_configured(),
            badge=self.status_badge(),
        )

    @abstractmethod
    async def get_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 200,
    ) -> list[OHLCVBar]:
        """Fetch normalized historical OHLCV bars."""

    @abstractmethod
    async def get_quote(self, symbol: str) -> LiveTick:
        """Fetch a normalized live quote tick."""

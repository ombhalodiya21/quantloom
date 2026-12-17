"""Provider contracts and shared provider exceptions for QuantLoom feeds."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Literal

from core.contracts import Instrument, OHLCVBar


class ProviderError(Exception):
    """Base error raised by market-data feed providers."""


class ProviderRateLimitError(ProviderError):
    """Raised when an upstream provider rejects a request due to rate limits."""


class ProviderUnavailableError(ProviderError):
    """Raised when an upstream provider is unreachable or returns no usable data."""


class BaseFeedProvider(ABC):
    """Abstract market-data feed provider.

    Implementations must never block the asyncio event loop directly; blocking
    client libraries belong inside ``asyncio.to_thread``.
    """

    name: str = "base"
    tier: Literal["free", "byo_api"] = "free"
    # Freshness semantics advertised to FeedRouter provenance.
    freshness: Literal["live", "delayed"] = "delayed"

    @abstractmethod
    async def fetch_ohlcv(
        self, instrument: Instrument, timeframe: str, limit: int = 300
    ) -> list[OHLCVBar]:
        """Fetch normalized OHLCV bars in ascending timestamp order."""
        raise NotImplementedError

    @abstractmethod
    async def fetch_quote(self, instrument: Instrument) -> dict:
        """Fetch a normalized latest quote snapshot for ``instrument``."""
        raise NotImplementedError


__all__ = [
    "BaseFeedProvider",
    "ProviderError",
    "ProviderRateLimitError",
    "ProviderUnavailableError",
]

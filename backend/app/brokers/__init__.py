"""Unified BaseBroker contract, extensible plugin registry, and live/sandbox adapters."""

from .base import (
    BaseBroker,
    BrokerAuthError,
    BrokerBalance,
    BrokerError,
    BrokerHealth,
    BrokerOrderModifyRequest,
    BrokerOrderRequest,
    BrokerOrderResult,
    BrokerPosition,
    BrokerTimeoutError,
    RateLimitExceededError,
    StaticIpMismatchError,
)
from .binance_adapter import BinanceLiveBroker, BinanceUserDataStream, round_to_step
from .kotak_neo_adapter import KotakNeoBroker, ScripMasterEntry, TokenBucketRateLimiter
from .registry import BrokerPluginRegistry, BrokerPluginSpec

broker_plugin_registry = BrokerPluginRegistry()
broker_plugin_registry.register(
    BrokerPluginSpec(
        broker_id="binance",
        display_name="Binance Spot Live / Testnet",
        asset_classes=("CRYPTO",),
        supports_testnet=True,
        requires_static_ip=False,
        factory=BinanceLiveBroker,
    )
)
broker_plugin_registry.register(
    BrokerPluginSpec(
        broker_id="kotak_neo",
        display_name="Kotak Neo (India NSE / BSE / NFO)",
        asset_classes=("IN_EQUITY", "IN_FNO"),
        supports_testnet=False,
        requires_static_ip=True,
        factory=KotakNeoBroker,
    )
)

__all__ = [
    "BaseBroker",
    "BinanceLiveBroker",
    "BinanceUserDataStream",
    "BrokerAuthError",
    "BrokerBalance",
    "BrokerError",
    "BrokerHealth",
    "BrokerOrderModifyRequest",
    "BrokerOrderRequest",
    "BrokerOrderResult",
    "BrokerPluginRegistry",
    "BrokerPluginSpec",
    "BrokerPosition",
    "BrokerTimeoutError",
    "KotakNeoBroker",
    "RateLimitExceededError",
    "ScripMasterEntry",
    "StaticIpMismatchError",
    "TokenBucketRateLimiter",
    "broker_plugin_registry",
    "round_to_step",
]

---
title: Broker Plugin SDK (BaseBroker)
category: Operations & SDK
order: 8
slug: broker-sdk
summary: Extending QuantLoom with custom venue adapters implementing the strict BaseBroker abstract interface.
---

## Unified `BaseBroker` Contract

Every live or sandbox venue adapter in `backend/app/brokers/` implements `BaseBroker` (`backend/app/brokers/base.py`):

```python
from app.brokers.base import (
    BaseBroker,
    BrokerBalance,
    BrokerHealth,
    BrokerOrderModifyRequest,
    BrokerOrderRequest,
    BrokerOrderResult,
    BrokerPosition,
)


class CustomExchangeBroker(BaseBroker):
    broker_id = "custom_venue"
    display_name = "Custom Venue"
    supported_asset_classes = ("CRYPTO",)

    async def connect(self) -> BrokerHealth: ...
    async def disconnect(self) -> None: ...
    async def get_balances(self) -> list[BrokerBalance]: ...
    async def get_positions(self) -> list[BrokerPosition]: ...
    async def place_order(self, order: BrokerOrderRequest) -> BrokerOrderResult: ...
    async def modify_order(
        self, order_id: str, changes: BrokerOrderModifyRequest
    ) -> BrokerOrderResult: ...
    async def cancel_order(self, order_id: str, symbol: str | None = None) -> BrokerOrderResult: ...
    async def get_order_book(self, symbol: str, depth: int = 10): ...
    async def health_check(self) -> BrokerHealth: ...
```

## Adapter Safety Checklist

- Override `quantize_order()` using `Decimal` `ROUND_FLOOR` so lot sizes and tick increments match exchange precision before `RiskManager` validation.
- Attach deterministic `client_order_id` tags to support `get_order_by_client_id()` reconciliation after timeouts.
- Never place live orders from unconfirmed AI endpoints; route all live authorizations through `StepUpConfirmModal` and the global Kill Switch.

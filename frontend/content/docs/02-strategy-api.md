---
title: Strategy API & Zero-Lookahead Decimal Math
category: Foundations
order: 2
slug: strategy-api
summary: Strict t -> t+1 execution model, Strategy lifecycle methods, StrategyContext fields, and Decimal ledger guarantees.
---

## Zero-Lookahead Execution (`t -> t+1`)

Every signal emitted during bar `t` inside `on_bar(context, bar)` is queued into `context._pending_orders` and filled on bar `t+1` (or rejected/expired cleanly if limit conditions are not met). Reading future bars or peeking at unfilled bars is impossible because `context.history` grows strictly one bar per step.

## Strategy Lifecycle & Signatures

All QuantLoom strategies subclass `Strategy` from `app.backtest.strategy`:

```python
from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class EmaCrossoverStrategy(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.fast_period = 9
        self.slow_period = 21
        self.fast_ema = None
        self.slow_ema = None
        context.log(f"Initialized on {context.symbol} ({context.timeframe})")

    def _ema(self, prev: float | None, price: float, period: int) -> float:
        alpha = 2.0 / (period + 1)
        return price if prev is None else (price - prev) * alpha + prev

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        self.fast_ema = self._ema(self.fast_ema, bar.close, self.fast_period)
        self.slow_ema = self._ema(self.slow_ema, bar.close, self.slow_period)
        if len(context.history) < self.slow_period:
            return

        qty_held = context.positions.get(context.symbol, 0.0)
        if self.fast_ema > self.slow_ema and qty_held <= 0.0:
            qty = round((context.cash * 0.9) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif self.fast_ema < self.slow_ema and qty_held > 0.0:
            self.sell(context.symbol, qty_held, order_type="MARKET")
```

## Context & Bar Reference

- `BarEvent`: `timestamp: int`, `open: float`, `high: float`, `low: float`, `close: float`, `volume: float`, `index: int`.
- `StrategyContext`: `symbol`, `timeframe`, `initial_capital`, `cash`, `positions: dict[str, float]`, `history: list[BarEvent]`, `position(symbol)`, `equity(current_price)`, `log(message)`.
- **Decimal Financial Math Invariant**: All internal portfolio cash balances, fill fees, statutory taxes, realized PnL, and slippage totals inside `backend/app/quant` and `backend/app/execution` use Python `Decimal` rather than binary `float`.

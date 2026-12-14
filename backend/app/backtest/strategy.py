from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from ..quant.decimal_utils import Q6, Q8, ZERO, dec, json_num
from .margin import MultiCurrencyLedger, convert_currency_dec, infer_symbol_currency
from .scheduler import ScheduleRegistry, resolve_exchange_for_symbol


class BarEvent(BaseModel):
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    index: int = 0


class OrderRequest(BaseModel):
    order_id: int
    symbol: str
    side: Literal["BUY", "SELL"]
    qty: float = Field(gt=0)
    order_type: Literal["MARKET", "LIMIT"] = "MARKET"
    limit_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    submitted_bar_index: int
    submitted_timestamp: int


class FillRecord(BaseModel):
    order_id: int
    timestamp: int
    symbol: str
    side: Literal["BUY", "SELL"]
    qty: float
    price: float
    commission: float
    slippage_cost: float
    order_type: Literal["MARKET", "LIMIT"]


class TradeRecord(BaseModel):
    trade_id: int
    symbol: str
    side: str
    qty: float
    entry_time: int
    entry_price: float
    exit_time: int
    exit_price: float
    gross_pnl: float
    commission: float
    slippage_cost: float
    net_pnl: float
    return_pct: float


class CurvePoint(BaseModel):
    timestamp: int
    value: float


class BacktestMetrics(BaseModel):
    initial_capital: float
    final_equity: float
    net_profit: float
    total_return_pct: float
    cagr_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown_pct: float
    win_rate_pct: float
    profit_factor: float
    total_trades: int
    total_fills: int
    total_commission: float
    deflated_sharpe_ratio: float | None = None
    dsr_p_value: float | None = None
    dsr_expected_max_sharpe: float | None = None
    dsr_passes_95: bool | None = None
    n_trials: int = 1


class BacktestResult(BaseModel):
    symbol: str
    timeframe: str
    commission_model: str
    slippage_bps: float
    metrics: BacktestMetrics
    equity_curve: list[CurvePoint]
    drawdown_series: list[CurvePoint]
    trades: list[TradeRecord]
    fills: list[FillRecord]
    logs: list[str]


class StrategyContext:
    """Execution context exposed to strategies with strictly non-future bar history."""

    def __init__(
        self,
        symbol: str,
        timeframe: str,
        initial_capital: float | Decimal,
        *,
        base_currency: str | None = None,
        margin_mode: str = "CASH",
        exchange: str | None = None,
        india_segment: str | None = None,
        fx_usd_rates: dict[str, Decimal] | None = None,
    ) -> None:
        self.symbol = symbol.strip().upper()
        self.timeframe = timeframe
        self.india_segment = india_segment
        self.asset_currency = infer_symbol_currency(self.symbol, india_segment=india_segment)
        self.base_currency = (base_currency or self.asset_currency).strip().upper()
        self.margin_mode = margin_mode
        init_dec = dec(initial_capital)
        self.initial_capital: float | int = json_num(init_dec, places=Q8)
        self.cash_dec: Decimal = init_dec
        self.cash: float | int = json_num(init_dec, places=Q8)
        self.positions_dec: dict[str, Decimal] = {}
        self.positions: dict[str, float] = {}
        self.avg_entry_prices: dict[str, float] = {}
        self.avg_entry_dec: dict[str, Decimal] = {}
        self.ledger = MultiCurrencyLedger(
            base_currency=self.base_currency,
            cash_by_currency={self.base_currency: init_dec},
            fx_usd_rates=dict(fx_usd_rates) if fx_usd_rates else {},
        )
        self.schedule = ScheduleRegistry(
            default_exchange=exchange or resolve_exchange_for_symbol(self.symbol, india_segment)
        )
        self.history: list[BarEvent] = []
        self.logs: list[str] = []
        self._pending_orders: list[OrderRequest] = []
        self._next_order_id = 1

    def position(self, symbol: str | None = None) -> float:
        target = (symbol or self.symbol).strip().upper()
        return self.positions.get(target, 0.0)

    def equity(self, current_price: float | Decimal) -> float:
        qty_d = self.positions_dec.get(self.symbol, dec(self.positions.get(self.symbol, ZERO)))
        px_d = dec(current_price)
        if self.margin_mode != "CASH":
            avg_d = self.avg_entry_dec.get(self.symbol, px_d)
            unrealized_asset = (px_d - avg_d) * qty_d
            unrealized_base = convert_currency_dec(
                unrealized_asset,
                self.asset_currency,
                self.base_currency,
                fx_usd_rates=self.ledger.fx_usd_rates,
            )
            return json_num(self.cash_dec + unrealized_base, places=Q8)
        pos_val_base = convert_currency_dec(
            qty_d * px_d,
            self.asset_currency,
            self.base_currency,
            fx_usd_rates=self.ledger.fx_usd_rates,
        )
        eq_d = self.cash_dec + pos_val_base
        return json_num(eq_d, places=Q8)

    def log(self, message: str) -> None:
        if len(self.logs) < 500:
            self.logs.append(str(message))

    def queue_order(
        self,
        symbol: str,
        side: Literal["BUY", "SELL"],
        qty: float | Decimal,
        order_type: str = "MARKET",
        limit_price: float | Decimal | None = None,
        stop_loss: float | Decimal | None = None,
        take_profit: float | Decimal | None = None,
    ) -> OrderRequest:
        parsed_qty_d = dec(qty)
        if parsed_qty_d <= ZERO:
            raise ValueError("Order quantity must be positive")
        kind = str(order_type).strip().upper()
        if kind not in {"MARKET", "LIMIT"}:
            raise ValueError("order_type must be 'MARKET' or 'LIMIT'")
        limit_d = dec(limit_price) if limit_price is not None else None
        if kind == "LIMIT" and (limit_d is None or limit_d <= ZERO):
            raise ValueError("limit_price must be positive for LIMIT orders")
        sl_d = dec(stop_loss) if stop_loss is not None else None
        tp_d = dec(take_profit) if take_profit is not None else None

        bar_idx = self.history[-1].index if self.history else -1
        bar_ts = self.history[-1].timestamp if self.history else 0
        order = OrderRequest(
            order_id=self._next_order_id,
            symbol=symbol.strip().upper(),
            side=side,
            qty=json_num(parsed_qty_d, places=Q8),
            order_type="LIMIT" if kind == "LIMIT" else "MARKET",
            limit_price=json_num(limit_d, places=Q6) if limit_d is not None else None,
            stop_loss=json_num(sl_d, places=Q6) if sl_d is not None else None,
            take_profit=json_num(tp_d, places=Q6) if tp_d is not None else None,
            submitted_bar_index=bar_idx,
            submitted_timestamp=bar_ts,
        )
        self._next_order_id += 1
        self._pending_orders.append(order)
        return order


class Strategy(ABC):
    """Abstract QuantLoom event-driven strategy base class."""

    def __init__(self) -> None:
        self._context: StrategyContext | None = None

    def bind_context(self, context: StrategyContext) -> None:
        self._context = context

    def initialize(self, context: StrategyContext) -> None:  # noqa: B027
        """Optional lifecycle hook called once before bar replay begins."""

    @abstractmethod
    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        """Called chronologically on each completed bar (with zero future look-ahead)."""

    def buy(
        self,
        symbol: str,
        qty: float,
        order_type: str = "MARKET",
        limit_price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> None:
        if self._context is None:
            raise RuntimeError("Strategy context is not bound")
        self._context.queue_order(
            symbol=symbol,
            side="BUY",
            qty=qty,
            order_type=order_type,
            limit_price=limit_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
        )

    def sell(
        self,
        symbol: str,
        qty: float,
        order_type: str = "MARKET",
        limit_price: float | None = None,
    ) -> None:
        if self._context is None:
            raise RuntimeError("Strategy context is not bound")
        self._context.queue_order(
            symbol=symbol,
            side="SELL",
            qty=qty,
            order_type=order_type,
            limit_price=limit_price,
        )

    def log(self, message: str) -> None:
        if self._context is not None:
            self._context.log(message)

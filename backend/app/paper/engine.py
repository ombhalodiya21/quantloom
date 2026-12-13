from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..market_data.base import LiveTick
from ..market_data.hub import MarketDataRegistry
from ..quant.decimal_utils import BPS_DIV as _BPS_DIV
from ..quant.decimal_utils import ONE as _ONE
from ..quant.decimal_utils import Q2 as _Q2
from ..quant.decimal_utils import Q4 as _Q4
from ..quant.decimal_utils import Q6 as _Q6
from ..quant.decimal_utils import Q8 as _Q8
from ..quant.decimal_utils import ZERO as _ZERO
from ..quant.decimal_utils import dec as _dec
from ..quant.decimal_utils import json_num
from .brokers import AlpacaPaperBroker, BinanceTestnetBroker, PaperBrokerError
from .models import PaperFill, PaperOrder, PaperPortfolio, PaperPosition

_QTY_EPS = _Q8
_MIN_PX = _Q4


def _q(value: Decimal, step: Decimal) -> int | float:
    return json_num(value, places=step)


class PaperOrderError(ValueError):
    """Raised when a paper order violates validation, balance, or risk constraints."""


def _compute_commission_dec(broker_mode: str, notional: Decimal) -> Decimal:
    gross = max(_ZERO, notional)
    if broker_mode == "binance_testnet":
        rate = Decimal("0.001")
    elif broker_mode == "alpaca_paper":
        rate = _ZERO
    else:
        rate = Decimal("0.0005")
    return (gross * rate).quantize(_Q6, rounding=ROUND_HALF_UP)


def _compute_commission(broker_mode: str, notional: float | Decimal) -> int | float:
    return json_num(_compute_commission_dec(broker_mode, _dec(notional)), places=_Q6)


class PaperTradingEngine:
    """Async virtual brokerage ledger & tick-driven order matching engine."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        market_registry: MarketDataRegistry,
        binance_testnet: BinanceTestnetBroker,
        alpaca_paper: AlpacaPaperBroker,
        is_kill_switch_engaged: Callable[[], bool] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.market_registry = market_registry
        self.binance_testnet = binance_testnet
        self.alpaca_paper = alpaca_paper
        self._is_kill_switch_engaged = is_kill_switch_engaged
        self._lock = asyncio.Lock()
        self._listener_registered = False

    async def start(self) -> None:
        if not self._listener_registered:
            await self.market_registry.add_tick_listener(self.on_tick)
            self._listener_registered = True

    async def stop(self) -> None:
        if self._listener_registered:
            await self.market_registry.remove_tick_listener(self.on_tick)
            self._listener_registered = False

    async def _ensure_portfolio_locked(
        self,
        session: AsyncSession,
        portfolio_id: str = "default",
    ) -> PaperPortfolio:
        portfolio = await session.get(PaperPortfolio, portfolio_id)
        if portfolio is None:
            portfolio = PaperPortfolio(
                id=portfolio_id,
                name="QuantLoom Local Paper Ledger",
                broker_mode="quantloom_local",
                currency="USD",
                initial_cash=Decimal("100000.0"),
                cash_balance=Decimal("100000.0"),
                realized_pnl=_ZERO,
                slippage_bps=Decimal("5.0"),
            )
            session.add(portfolio)
            await session.flush()
        return portfolio

    def _current_mark(self, symbol: str) -> tuple[Decimal, Decimal, Decimal]:
        """Return (last_price, bid, ask) in Decimal using hub tick or reference fallback."""
        clean = symbol.strip().upper()
        tick = self.market_registry.get_latest_tick(clean)
        if tick is not None:
            px = _dec(tick.price)
            min_spread = _Q4 if px < Decimal("10") else _Q2
            spread = max(min_spread, px * Decimal("0.0003"))
            bid = (
                _dec(tick.bid)
                if tick.bid is not None
                else (px - spread).quantize(_Q4, rounding=ROUND_HALF_UP)
            )
            ask = (
                _dec(tick.ask)
                if tick.ask is not None
                else (px + spread).quantize(_Q4, rounding=ROUND_HALF_UP)
            )
            return px, bid, ask

        last_px = self.market_registry.get_latest_price(clean)
        px = _dec(last_px) if last_px is not None else Decimal("150.0")
        min_spread = _Q4 if px < Decimal("10") else _Q2
        spread = max(min_spread, px * Decimal("0.0003"))
        return (
            px,
            (px - spread).quantize(_Q4, rounding=ROUND_HALF_UP),
            (px + spread).quantize(_Q4, rounding=ROUND_HALF_UP),
        )

    async def reset_portfolio(
        self,
        *,
        initial_cash: float | Decimal = Decimal("100000.0"),
        currency: str = "USD",
        broker_mode: str = "quantloom_local",
        slippage_bps: float | Decimal = Decimal("5.0"),
        portfolio_id: str = "default",
    ) -> dict[str, object]:
        init_d = _dec(initial_cash)
        slip_d = _dec(slippage_bps)
        async with self._lock, self.session_factory() as session:
            portfolio = await self._ensure_portfolio_locked(session, portfolio_id)
            await session.execute(delete(PaperFill).where(PaperFill.portfolio_id == portfolio_id))
            await session.execute(delete(PaperOrder).where(PaperOrder.portfolio_id == portfolio_id))
            await session.execute(
                delete(PaperPosition).where(PaperPosition.portfolio_id == portfolio_id)
            )
            portfolio.initial_cash = init_d
            portfolio.cash_balance = init_d
            portfolio.realized_pnl = _ZERO
            portfolio.currency = currency.upper()
            portfolio.broker_mode = broker_mode
            portfolio.slippage_bps = slip_d
            await session.commit()

        return await self.get_snapshot(portfolio_id=portfolio_id)

    async def set_broker_mode(
        self,
        *,
        broker_mode: str,
        currency: str | None = None,
        portfolio_id: str = "default",
    ) -> dict[str, object]:
        async with self._lock, self.session_factory() as session:
            portfolio = await self._ensure_portfolio_locked(session, portfolio_id)
            portfolio.broker_mode = broker_mode
            if currency is not None:
                portfolio.currency = currency.upper()
            await session.commit()
        return await self.get_snapshot(portfolio_id=portfolio_id)

    async def submit_order(
        self,
        *,
        symbol: str,
        side: str,
        order_type: str,
        qty: float,
        limit_price: float | None = None,
        stop_price: float | None = None,
        take_profit_price: float | None = None,
        stop_loss_price: float | None = None,
        broker_mode: str | None = None,
        api_key: str = "",
        api_secret: str = "",
        portfolio_id: str = "default",
    ) -> dict[str, object]:
        if self._is_kill_switch_engaged and self._is_kill_switch_engaged():
            raise PaperOrderError("Emergency Kill Switch is engaged for Paper Trading.")

        clean_symbol = symbol.strip().upper()
        clean_side = side.strip().upper()
        clean_type = order_type.strip().upper()
        qty_d = _dec(qty)
        limit_d = _dec(limit_price) if limit_price is not None else None
        stop_d = _dec(stop_price) if stop_price is not None else None
        tp_d = _dec(take_profit_price) if take_profit_price is not None else None
        sl_d = _dec(stop_loss_price) if stop_loss_price is not None else None

        if qty_d <= _ZERO:
            raise PaperOrderError("Order quantity must be positive.")
        if clean_side not in {"BUY", "SELL"}:
            raise PaperOrderError(f"Unsupported order side '{side}'.")
        if clean_type not in {"MARKET", "LIMIT", "STOP_LOSS", "BRACKET"}:
            raise PaperOrderError(f"Unsupported order type '{order_type}'.")
        if clean_type == "LIMIT" and (limit_d is None or limit_d <= _ZERO):
            raise PaperOrderError("LIMIT orders require a positive limit_price.")
        if clean_type == "STOP_LOSS" and (stop_d is None or stop_d <= _ZERO):
            raise PaperOrderError("STOP_LOSS orders require a positive stop_price.")
        if clean_type == "BRACKET" and tp_d is None and sl_d is None:
            raise PaperOrderError(
                "BRACKET orders require take_profit_price and/or stop_loss_price."
            )

        await self.market_registry.ensure_symbol_tracked(clean_symbol)

        async with self._lock, self.session_factory() as session:
            portfolio = await self._ensure_portfolio_locked(session, portfolio_id)
            active_broker = broker_mode or portfolio.broker_mode

            # External sandbox routing (Binance Testnet or Alpaca Paper)
            if active_broker == "binance_testnet":
                receipt = await self.binance_testnet.place_order(
                    symbol=clean_symbol,
                    side=clean_side,
                    order_type=clean_type,
                    qty=json_num(qty_d, places=_Q8),
                    limit_price=json_num(limit_d, places=_Q6) if limit_d is not None else None,
                    stop_price=json_num(stop_d, places=_Q6) if stop_d is not None else None,
                    api_key=api_key,
                    api_secret=api_secret,
                )
                order = PaperOrder(
                    id=str(uuid.uuid4()),
                    portfolio_id=portfolio_id,
                    broker_mode="binance_testnet",
                    external_order_id=receipt.external_order_id,
                    symbol=clean_symbol,
                    side=clean_side,
                    order_type=clean_type,
                    qty=qty_d,
                    filled_qty=_dec(receipt.filled_qty),
                    limit_price=limit_d,
                    stop_price=stop_d,
                    take_profit_price=tp_d,
                    stop_loss_price=sl_d,
                    status=receipt.status,
                    avg_fill_price=(
                        _dec(receipt.avg_fill_price)
                        if receipt.avg_fill_price is not None
                        else None
                    ),
                    reason=receipt.message,
                )
                session.add(order)
                if receipt.status == "FILLED" and receipt.avg_fill_price is not None:
                    await self._record_fill_and_position_locked(
                        session=session,
                        portfolio=portfolio,
                        order=order,
                        fill_px=_dec(receipt.avg_fill_price),
                        slippage_cost=_ZERO,
                        check_cash=False,
                    )
                await session.commit()
                return self._order_to_dict(order)

            if active_broker == "alpaca_paper":
                receipt = await self.alpaca_paper.place_order(
                    symbol=clean_symbol,
                    side=clean_side,
                    order_type=clean_type,
                    qty=json_num(qty_d, places=_Q8),
                    limit_price=json_num(limit_d, places=_Q6) if limit_d is not None else None,
                    stop_price=json_num(stop_d, places=_Q6) if stop_d is not None else None,
                    take_profit_price=json_num(tp_d, places=_Q6) if tp_d is not None else None,
                    stop_loss_price=json_num(sl_d, places=_Q6) if sl_d is not None else None,
                    api_key=api_key,
                    api_secret=api_secret,
                )
                order = PaperOrder(
                    id=str(uuid.uuid4()),
                    portfolio_id=portfolio_id,
                    broker_mode="alpaca_paper",
                    external_order_id=receipt.external_order_id,
                    symbol=clean_symbol,
                    side=clean_side,
                    order_type=clean_type,
                    qty=qty_d,
                    filled_qty=_dec(receipt.filled_qty),
                    limit_price=limit_d,
                    stop_price=stop_d,
                    take_profit_price=tp_d,
                    stop_loss_price=sl_d,
                    status=receipt.status,
                    avg_fill_price=(
                        _dec(receipt.avg_fill_price)
                        if receipt.avg_fill_price is not None
                        else None
                    ),
                    reason=receipt.message,
                )
                session.add(order)
                if receipt.status == "FILLED" and receipt.avg_fill_price is not None:
                    await self._record_fill_and_position_locked(
                        session=session,
                        portfolio=portfolio,
                        order=order,
                        fill_px=_dec(receipt.avg_fill_price),
                        slippage_cost=_ZERO,
                        check_cash=False,
                    )
                await session.commit()
                return self._order_to_dict(order)

            # QuantLoom Local Paper Ledger matching
            group_id = str(uuid.uuid4()) if clean_type == "BRACKET" else None
            order = PaperOrder(
                id=str(uuid.uuid4()),
                portfolio_id=portfolio_id,
                broker_mode="quantloom_local",
                symbol=clean_symbol,
                side=clean_side,
                order_type=clean_type,
                qty=qty_d,
                filled_qty=_ZERO,
                limit_price=limit_d,
                stop_price=stop_d,
                take_profit_price=tp_d,
                stop_loss_price=sl_d,
                bracket_group_id=group_id,
                status="OPEN",
                reason="Submitted to QuantLoom matching engine",
            )
            session.add(order)
            await session.flush()

            last_px, bid, ask = self._current_mark(clean_symbol)
            slip_rate = max(_ZERO, _dec(portfolio.slippage_bps)) / _BPS_DIV

            immediate_fill_px: Decimal | None = None
            immediate_slip = _ZERO

            if clean_type == "MARKET" or (clean_type == "BRACKET" and limit_d is None):
                ref_px = ask if clean_side == "BUY" else bid
                immediate_fill_px = (
                    ref_px * (_ONE + slip_rate)
                    if clean_side == "BUY"
                    else max(_MIN_PX, ref_px * (_ONE - slip_rate))
                )
                immediate_slip = abs(immediate_fill_px - ref_px) * qty_d
            elif clean_type in {"LIMIT", "BRACKET"} and limit_d is not None:
                if clean_side == "BUY" and ask <= limit_d:
                    immediate_fill_px = min(ask, limit_d)
                elif clean_side == "SELL" and bid >= limit_d:
                    immediate_fill_px = max(bid, limit_d)
            elif clean_type == "STOP_LOSS" and stop_d is not None:
                if clean_side == "BUY" and ask >= stop_d:
                    immediate_fill_px = ask * (_ONE + slip_rate)
                    immediate_slip = abs(immediate_fill_px - ask) * qty_d
                elif clean_side == "SELL" and bid <= stop_d:
                    immediate_fill_px = max(_MIN_PX, bid * (_ONE - slip_rate))
                    immediate_slip = abs(bid - immediate_fill_px) * qty_d

            if immediate_fill_px is not None:
                await self._execute_local_fill_locked(
                    session=session,
                    portfolio=portfolio,
                    order=order,
                    fill_px=immediate_fill_px,
                    slippage_cost=immediate_slip,
                    last_mark=last_px,
                )

            await session.commit()
            return self._order_to_dict(order)

    async def on_tick(self, tick: LiveTick) -> None:
        """Match any open LIMIT, STOP_LOSS, or BRACKET orders triggered by live ticks."""
        clean_symbol = tick.symbol.strip().upper()
        tick_px = _dec(tick.price)
        bid = _dec(tick.bid) if tick.bid is not None else tick_px
        ask = _dec(tick.ask) if tick.ask is not None else tick_px

        async with self._lock, self.session_factory() as session:
            stmt = (
                select(PaperOrder)
                .where(
                    PaperOrder.symbol == clean_symbol,
                    PaperOrder.status == "OPEN",
                    PaperOrder.broker_mode == "quantloom_local",
                )
                .order_by(PaperOrder.created_at.asc())
            )
            open_orders = list((await session.scalars(stmt)).all())
            if not open_orders:
                return

            portfolios: dict[str, PaperPortfolio] = {}
            for order in open_orders:
                # Re-check in case an OCO sibling cancelled this order earlier in loop
                if order.status != "OPEN":
                    continue

                portfolio = portfolios.get(order.portfolio_id)
                if portfolio is None:
                    portfolio = await self._ensure_portfolio_locked(session, order.portfolio_id)
                    portfolios[order.portfolio_id] = portfolio

                slip_rate = max(_ZERO, _dec(portfolio.slippage_bps)) / _BPS_DIV
                fill_px: Decimal | None = None
                slip_cost = _ZERO
                order_qty_d = _dec(order.qty)

                if order.order_type in {"LIMIT", "BRACKET"} and order.limit_price is not None:
                    limit_d = _dec(order.limit_price)
                    if order.side == "BUY" and ask <= limit_d:
                        fill_px = min(ask, limit_d)
                    elif order.side == "SELL" and bid >= limit_d:
                        fill_px = max(bid, limit_d)
                elif order.order_type == "STOP_LOSS" and order.stop_price is not None:
                    stop_d = _dec(order.stop_price)
                    if order.side == "BUY" and ask >= stop_d:
                        fill_px = ask * (_ONE + slip_rate)
                        slip_cost = abs(fill_px - ask) * order_qty_d
                    elif order.side == "SELL" and bid <= stop_d:
                        fill_px = max(_MIN_PX, bid * (_ONE - slip_rate))
                        slip_cost = abs(bid - fill_px) * order_qty_d

                if fill_px is not None:
                    try:
                        await self._execute_local_fill_locked(
                            session=session,
                            portfolio=portfolio,
                            order=order,
                            fill_px=fill_px,
                            slippage_cost=slip_cost,
                            last_mark=tick_px,
                        )
                    except PaperOrderError as exc:
                        order.status = "REJECTED"
                        order.reason = str(exc)

            await session.commit()

    async def _execute_local_fill_locked(
        self,
        *,
        session: AsyncSession,
        portfolio: PaperPortfolio,
        order: PaperOrder,
        fill_px: Decimal,
        slippage_cost: Decimal,
        last_mark: Decimal,
    ) -> None:
        _ = last_mark
        await self._record_fill_and_position_locked(
            session=session,
            portfolio=portfolio,
            order=order,
            fill_px=fill_px,
            slippage_cost=slippage_cost,
            check_cash=True,
        )

        # Spawn OCO TP / SL child legs when a parent BRACKET entry order fills
        if order.order_type == "BRACKET" and order.parent_order_id is None:
            exit_side = "SELL" if order.side == "BUY" else "BUY"
            group_id = order.bracket_group_id or str(uuid.uuid4())
            if order.take_profit_price is not None:
                session.add(
                    PaperOrder(
                        id=str(uuid.uuid4()),
                        portfolio_id=order.portfolio_id,
                        broker_mode=order.broker_mode,
                        symbol=order.symbol,
                        side=exit_side,
                        order_type="LIMIT",
                        qty=order.qty,
                        limit_price=order.take_profit_price,
                        bracket_group_id=group_id,
                        parent_order_id=order.id,
                        status="OPEN",
                        reason="Bracket Take-Profit leg",
                    )
                )
            if order.stop_loss_price is not None:
                session.add(
                    PaperOrder(
                        id=str(uuid.uuid4()),
                        portfolio_id=order.portfolio_id,
                        broker_mode=order.broker_mode,
                        symbol=order.symbol,
                        side=exit_side,
                        order_type="STOP_LOSS",
                        qty=order.qty,
                        stop_price=order.stop_loss_price,
                        bracket_group_id=group_id,
                        parent_order_id=order.id,
                        status="OPEN",
                        reason="Bracket Stop-Loss leg",
                    )
                )

        # Cancel OCO sibling legs when one child leg of a bracket fills
        if order.parent_order_id is not None and order.bracket_group_id is not None:
            siblings = (
                await session.scalars(
                    select(PaperOrder).where(
                        PaperOrder.bracket_group_id == order.bracket_group_id,
                        PaperOrder.parent_order_id.is_not(None),
                        PaperOrder.id != order.id,
                        PaperOrder.status == "OPEN",
                    )
                )
            ).all()
            for sibling in siblings:
                sibling.status = "CANCELLED"
                sibling.reason = f"OCO cancelled after sibling {order.order_type} filled"

    async def _record_fill_and_position_locked(
        self,
        *,
        session: AsyncSession,
        portfolio: PaperPortfolio,
        order: PaperOrder,
        fill_px: Decimal | float,
        slippage_cost: Decimal | float,
        check_cash: bool,
    ) -> None:
        qty_d = _dec(order.qty)
        rounded_px_d = _dec(fill_px).quantize(_Q6, rounding=ROUND_HALF_UP)
        notional_d = qty_d * rounded_px_d
        commission_d = _compute_commission_dec(order.broker_mode, notional_d)

        pos = await session.scalar(
            select(PaperPosition).where(
                PaperPosition.portfolio_id == portfolio.id,
                PaperPosition.symbol == order.symbol,
            )
        )
        signed_pos_d = (
            (_dec(pos.qty) if pos.side == "LONG" else -_dec(pos.qty))
            if pos is not None and _dec(pos.qty) > _QTY_EPS
            else _ZERO
        )
        cash_d = _dec(portfolio.cash_balance)

        # Check buying power when increasing long exposure locally
        if check_cash and order.side == "BUY" and signed_pos_d >= _ZERO:
            required_d = notional_d + commission_d
            if required_d > cash_d:
                raise PaperOrderError(
                    f"Insufficient virtual cash: need {required_d:.2f}, available {cash_d:.2f}."
                )

        realized_pnl_d = _ZERO
        if order.side == "BUY":
            cash_d = cash_d - notional_d - commission_d
            if signed_pos_d < _ZERO:
                short_qty_d = abs(signed_pos_d)
                cover_qty_d = min(qty_d, short_qty_d)
                assert pos is not None
                realized_pnl_d = (_dec(pos.avg_entry_price) - rounded_px_d) * cover_qty_d
                new_signed_d = signed_pos_d + qty_d
            else:
                new_signed_d = signed_pos_d + qty_d
        else:
            cash_d = cash_d + notional_d - commission_d
            if signed_pos_d > _ZERO:
                close_qty_d = min(qty_d, signed_pos_d)
                assert pos is not None
                realized_pnl_d = (rounded_px_d - _dec(pos.avg_entry_price)) * close_qty_d
                new_signed_d = signed_pos_d - qty_d
            else:
                new_signed_d = signed_pos_d - qty_d

        portfolio.cash_balance = cash_d.quantize(_Q8, rounding=ROUND_HALF_UP)
        portfolio.realized_pnl = (_dec(portfolio.realized_pnl) + realized_pnl_d).quantize(
            _Q8, rounding=ROUND_HALF_UP
        )

        if abs(new_signed_d) <= _QTY_EPS:
            if pos is not None:
                await session.delete(pos)
        else:
            new_side = "LONG" if new_signed_d > _ZERO else "SHORT"
            new_abs_d = abs(new_signed_d)
            if pos is None:
                pos = PaperPosition(
                    portfolio_id=portfolio.id,
                    symbol=order.symbol,
                    side=new_side,
                    qty=new_abs_d.quantize(_Q6, rounding=ROUND_HALF_UP),
                    avg_entry_price=rounded_px_d,
                    realized_pnl=realized_pnl_d.quantize(_Q6, rounding=ROUND_HALF_UP),
                )
                session.add(pos)
            else:
                same_direction = (
                    signed_pos_d > _ZERO and new_signed_d > _ZERO and order.side == "BUY"
                ) or (signed_pos_d < _ZERO and new_signed_d < _ZERO and order.side == "SELL")
                if same_direction:
                    prev_abs_d = abs(signed_pos_d)
                    weighted_entry = (
                        prev_abs_d * _dec(pos.avg_entry_price) + qty_d * rounded_px_d
                    ) / new_abs_d
                    pos.avg_entry_price = weighted_entry.quantize(_Q6, rounding=ROUND_HALF_UP)
                elif (signed_pos_d >= _ZERO and new_signed_d < _ZERO) or (
                    signed_pos_d <= _ZERO and new_signed_d > _ZERO
                ):
                    pos.avg_entry_price = rounded_px_d
                pos.side = new_side
                pos.qty = new_abs_d.quantize(_Q6, rounding=ROUND_HALF_UP)
                pos.realized_pnl = (_dec(pos.realized_pnl) + realized_pnl_d).quantize(
                    _Q6, rounding=ROUND_HALF_UP
                )

        order.status = "FILLED"
        order.filled_qty = qty_d.quantize(_Q6, rounding=ROUND_HALF_UP)
        order.avg_fill_price = rounded_px_d
        order.reason = f"Filled @ {rounded_px_d:.4f}"

        session.add(
            PaperFill(
                id=str(uuid.uuid4()),
                portfolio_id=portfolio.id,
                order_id=order.id,
                symbol=order.symbol,
                side=order.side,
                order_type=order.order_type,
                qty=qty_d.quantize(_Q6, rounding=ROUND_HALF_UP),
                fill_price=rounded_px_d,
                commission=commission_d.quantize(_Q6, rounding=ROUND_HALF_UP),
                slippage_cost=_dec(slippage_cost).quantize(_Q6, rounding=ROUND_HALF_UP),
                realized_pnl=realized_pnl_d.quantize(_Q4, rounding=ROUND_HALF_UP),
                broker_mode=order.broker_mode,
                executed_at=datetime.now(UTC),
            )
        )

    async def cancel_order(
        self,
        *,
        order_id: str,
        api_key: str = "",
        api_secret: str = "",
        portfolio_id: str = "default",
    ) -> dict[str, object]:
        async with self._lock, self.session_factory() as session:
            order = await session.scalar(
                select(PaperOrder).where(
                    PaperOrder.id == order_id,
                    PaperOrder.portfolio_id == portfolio_id,
                )
            )
            if order is None:
                raise PaperOrderError(f"Order '{order_id}' not found.")
            if order.status != "OPEN":
                raise PaperOrderError(
                    f"Order '{order_id}' cannot be cancelled (status={order.status})."
                )

            if order.broker_mode == "binance_testnet" and order.external_order_id:
                with contextlib.suppress(PaperBrokerError):
                    await self.binance_testnet.cancel_order(
                        symbol=order.symbol,
                        external_order_id=order.external_order_id,
                        api_key=api_key,
                        api_secret=api_secret,
                    )
            elif order.broker_mode == "alpaca_paper" and order.external_order_id:
                with contextlib.suppress(PaperBrokerError):
                    await self.alpaca_paper.cancel_order(
                        external_order_id=order.external_order_id,
                        api_key=api_key,
                        api_secret=api_secret,
                    )

            order.status = "CANCELLED"
            order.reason = "Cancelled by operator"
            await session.commit()
            return self._order_to_dict(order)

    async def cancel_all_open_orders(self, portfolio_id: str = "default") -> int:
        async with self._lock, self.session_factory() as session:
            open_orders = (
                await session.scalars(
                    select(PaperOrder).where(
                        PaperOrder.portfolio_id == portfolio_id,
                        PaperOrder.status == "OPEN",
                    )
                )
            ).all()
            for order in open_orders:
                order.status = "CANCELLED"
                order.reason = "Cancelled by Kill Switch"
            await session.commit()
            return len(open_orders)

    async def get_snapshot(self, portfolio_id: str = "default") -> dict[str, object]:
        async with self._lock, self.session_factory() as session:
            portfolio = await self._ensure_portfolio_locked(session, portfolio_id)
            positions = list(
                (
                    await session.scalars(
                        select(PaperPosition).where(PaperPosition.portfolio_id == portfolio_id)
                    )
                ).all()
            )
            open_orders = list(
                (
                    await session.scalars(
                        select(PaperOrder)
                        .where(
                            PaperOrder.portfolio_id == portfolio_id,
                            PaperOrder.status == "OPEN",
                        )
                        .order_by(PaperOrder.created_at.desc())
                    )
                ).all()
            )
            fills = list(
                (
                    await session.scalars(
                        select(PaperFill)
                        .where(PaperFill.portfolio_id == portfolio_id)
                        .order_by(PaperFill.executed_at.desc())
                        .limit(100)
                    )
                ).all()
            )

            pos_items: list[dict[str, object]] = []
            net_market_value_d = _ZERO
            total_unrealized_d = _ZERO
            for pos in positions:
                mark_px, _bid, _ask = self._current_mark(pos.symbol)
                mark_d = _dec(mark_px)
                qty_d = _dec(pos.qty)
                entry_d = _dec(pos.avg_entry_price)
                signed_qty_d = qty_d if pos.side == "LONG" else -qty_d
                net_market_value_d += signed_qty_d * mark_d
                unrealized_d = (
                    (mark_d - entry_d) * qty_d if pos.side == "LONG" else (entry_d - mark_d) * qty_d
                )
                total_unrealized_d += unrealized_d
                pos_items.append(
                    {
                        "symbol": pos.symbol,
                        "side": pos.side,
                        "qty": _q(qty_d, _Q6),
                        "avg_entry_price": _q(entry_d, _Q4),
                        "mark_price": _q(mark_d, _Q4),
                        "unrealized_pnl": _q(unrealized_d, _Q2),
                        "realized_pnl": _q(_dec(pos.realized_pnl), _Q2),
                    }
                )

            cash_d = _dec(portfolio.cash_balance)
            equity_d = cash_d + net_market_value_d
            await session.commit()

        return {
            "portfolio_id": portfolio.id,
            "name": portfolio.name,
            "broker_mode": portfolio.broker_mode,
            "currency": portfolio.currency,
            "initial_cash": _q(_dec(portfolio.initial_cash), _Q2),
            "cash_balance": _q(cash_d, _Q2),
            "equity": _q(equity_d, _Q2),
            "unrealized_pnl": _q(total_unrealized_d, _Q2),
            "realized_pnl": _q(_dec(portfolio.realized_pnl), _Q2),
            "slippage_bps": _q(_dec(portfolio.slippage_bps), _Q4),
            "positions": pos_items,
            "open_orders": [self._order_to_dict(o) for o in open_orders],
            "fills": [self._fill_to_dict(f) for f in fills],
            "broker_statuses": [
                {
                    "mode": "quantloom_local",
                    "label": "QuantLoom Local Paper Ledger",
                    "configured": True,
                    "endpoint": "Local Async SQLAlchemy + Tick Matcher",
                },
                {
                    "mode": "binance_testnet",
                    "label": "Binance Spot Testnet",
                    "configured": self.binance_testnet.is_configured(),
                    "endpoint": BinanceTestnetBroker.REST_BASE_URL,
                },
                {
                    "mode": "alpaca_paper",
                    "label": "Alpaca Paper Trading API",
                    "configured": self.alpaca_paper.is_configured(),
                    "endpoint": AlpacaPaperBroker.REST_BASE_URL,
                },
            ],
        }

    @staticmethod
    def _order_to_dict(order: PaperOrder) -> dict[str, object]:
        return {
            "id": order.id,
            "portfolio_id": order.portfolio_id,
            "broker_mode": order.broker_mode,
            "external_order_id": order.external_order_id,
            "symbol": order.symbol,
            "side": order.side,
            "order_type": order.order_type,
            "qty": _q(_dec(order.qty), _Q6),
            "filled_qty": _q(_dec(order.filled_qty), _Q6),
            "limit_price": (
                _q(_dec(order.limit_price), _Q6) if order.limit_price is not None else None
            ),
            "stop_price": (
                _q(_dec(order.stop_price), _Q6) if order.stop_price is not None else None
            ),
            "take_profit_price": (
                _q(_dec(order.take_profit_price), _Q6)
                if order.take_profit_price is not None
                else None
            ),
            "stop_loss_price": (
                _q(_dec(order.stop_loss_price), _Q6)
                if order.stop_loss_price is not None
                else None
            ),
            "bracket_group_id": order.bracket_group_id,
            "status": order.status,
            "avg_fill_price": (
                _q(_dec(order.avg_fill_price), _Q6)
                if order.avg_fill_price is not None
                else None
            ),
            "reason": order.reason,
            "created_at": order.created_at.isoformat(),
        }

    @staticmethod
    def _fill_to_dict(fill: PaperFill) -> dict[str, object]:
        return {
            "id": fill.id,
            "order_id": fill.order_id,
            "symbol": fill.symbol,
            "side": fill.side,
            "order_type": fill.order_type,
            "qty": _q(_dec(fill.qty), _Q6),
            "fill_price": _q(_dec(fill.fill_price), _Q6),
            "commission": _q(_dec(fill.commission), _Q6),
            "slippage_cost": _q(_dec(fill.slippage_cost), _Q6),
            "realized_pnl": _q(_dec(fill.realized_pnl), _Q4),
            "broker_mode": fill.broker_mode,
            "executed_at": fill.executed_at.isoformat(),
        }

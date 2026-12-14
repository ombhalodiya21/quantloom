from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation, Overflow

from ..market_data.base import OHLCVBar, normalize_utc_timestamp
from ..quant.decimal_utils import BPS_DIV as _BPS_DIV
from ..quant.decimal_utils import HUNDRED as _HUNDRED
from ..quant.decimal_utils import ONE as _ONE
from ..quant.decimal_utils import Q2 as _Q2
from ..quant.decimal_utils import Q4 as _Q4
from ..quant.decimal_utils import Q6 as _Q6
from ..quant.decimal_utils import Q8 as _Q8
from ..quant.decimal_utils import ZERO as _ZERO
from ..quant.decimal_utils import dec as _dec
from ..quant.decimal_utils import dec_sqrt, json_num
from ..quant.india_charges import calculate_india_charges
from .margin import (
    MarginMode,
    convert_currency_dec,
    estimate_margin_requirement,
    infer_symbol_currency,
)
from .strategy import (
    BacktestMetrics,
    BacktestResult,
    BarEvent,
    CurvePoint,
    FillRecord,
    OrderRequest,
    Strategy,
    StrategyContext,
    TradeRecord,
)

_PERIODS_PER_YEAR: dict[str, float] = {
    "1m": 252.0 * 390.0,
    "5m": 252.0 * 78.0,
    "15m": 252.0 * 26.0,
    "1h": 252.0 * 6.5,
    "1d": 252.0,
}

SUPPORTED_COMMISSION_MODELS = {
    "binance_spot",
    "binance_perp",
    "kotak_neo_equity",
    "kotak_neo_fno",
    "custom",
}

_MIN_PX = Decimal("0.0001")
_EIGHT_HOURS_SECS = 28_800


def _q(value: Decimal, step: Decimal) -> int | float:
    return json_num(value, places=step)


def calculate_commission_dec(
    model: str,
    side: str,
    notional: Decimal,
    custom_pct: Decimal | float | str = Decimal("0.1"),
    *,
    order_type: str = "MARKET",
    maker_fee_bps: Decimal | float | str | None = None,
    taker_fee_bps: Decimal | float | str | None = None,
    india_segment: str | None = None,
) -> Decimal:
    """Compute brokerage + statutory taxes per execution model using exact Decimal math."""
    gross = max(_ZERO, notional)
    if gross <= _ZERO:
        return _ZERO

    if model in {"binance_spot", "binance_perp"}:
        default_bps = Decimal("10") if model == "binance_spot" else Decimal("5")
        is_maker = order_type.upper() == "LIMIT"
        chosen_bps = (
            _dec(maker_fee_bps)
            if is_maker and maker_fee_bps is not None
            else (_dec(taker_fee_bps) if taker_fee_bps is not None else default_bps)
        )
        return gross * max(_ZERO, chosen_bps) / _BPS_DIV

    if model == "kotak_neo_equity":
        seg = india_segment or "NSE_EQ_CNC"
        return calculate_india_charges(segment=seg, side=side, notional=gross).total_charges

    if model == "kotak_neo_fno":
        seg = india_segment or "NFO_FUT"
        return calculate_india_charges(segment=seg, side=side, notional=gross).total_charges

    pct_dec = max(_ZERO, _dec(custom_pct)) / _HUNDRED
    return gross * pct_dec


def calculate_commission(
    model: str,
    side: str,
    notional: float | Decimal,
    custom_pct: float | Decimal = 0.1,
) -> float | int:
    """Compute brokerage + statutory taxes per execution model."""
    return json_num(
        calculate_commission_dec(model, side, _dec(notional), _dec(custom_pct)),
        places=_Q8,
    )


def _try_fill_order_dec(
    order: OrderRequest,
    bar: BarEvent,
    slippage_bps: Decimal,
) -> tuple[Decimal, Decimal] | None:
    """Evaluate order fill strictly in Decimal on bar t (for orders from <= t-1)."""
    slip_rate = max(_ZERO, slippage_bps) / _BPS_DIV
    open_d = _dec(bar.open)
    high_d = _dec(bar.high)
    low_d = _dec(bar.low)

    if order.order_type == "MARKET":
        if order.side == "BUY":
            fill_px = open_d * (_ONE + slip_rate)
            return fill_px, abs(fill_px - open_d)
        fill_px = max(_MIN_PX, open_d * (_ONE - slip_rate))
        return fill_px, abs(open_d - fill_px)

    limit_px = _dec(order.limit_price or "0")
    if order.side == "BUY" and low_d <= limit_px:
        return min(open_d, limit_px), _ZERO
    if order.side == "SELL" and high_d >= limit_px:
        return max(open_d, limit_px), _ZERO
    return None


def _evaluate_intrabar_exit(
    *,
    bar: BarEvent,
    stop_loss: Decimal | None,
    take_profit: Decimal | None,
    tie_breaker: str,
    slippage_bps: Decimal,
) -> tuple[str, Decimal, Decimal] | None:
    """Resolve intrabar SL/TP triggers deterministically in Decimal."""
    low_d = _dec(bar.low)
    high_d = _dec(bar.high)
    open_d = _dec(bar.open)
    close_d = _dec(bar.close)
    slip_rate = max(_ZERO, slippage_bps) / _BPS_DIV

    sl_hit = stop_loss is not None and low_d <= stop_loss
    tp_hit = take_profit is not None and high_d >= take_profit

    if not sl_hit and not tp_hit:
        return None

    chosen = "SL"
    if sl_hit and tp_hit:
        chosen = ("TP" if close_d < open_d else "SL") if tie_breaker == "ohlc_heuristic" else "SL"
    elif tp_hit:
        chosen = "TP"
    else:
        chosen = "SL"

    if chosen == "SL" and stop_loss is not None:
        raw_px = min(open_d, stop_loss)
        fill_px = max(_MIN_PX, raw_px * (_ONE - slip_rate))
        return "SL", fill_px, abs(raw_px - fill_px)

    assert take_profit is not None
    fill_px = max(open_d, take_profit)
    return "TP", fill_px, _ZERO


def run_event_driven_backtest(
    strategy: Strategy,
    bars: list[OHLCVBar],
    symbol: str,
    timeframe: str = "1h",
    initial_capital: Decimal | float | str = Decimal("100000"),
    slippage_bps: Decimal | float | str = Decimal("5"),
    commission_model: str = "binance_spot",
    commission_pct: Decimal | float | str = Decimal("0.1"),
    tie_breaker: str = "worst_case",
    max_volume_participation: Decimal | float | str | None = Decimal("0.05"),
    maker_fee_bps: Decimal | float | str | None = None,
    taker_fee_bps: Decimal | float | str | None = None,
    funding_rate_bps: Decimal | float | str = Decimal("0"),
    india_segment: str | None = None,
    base_currency: str | None = None,
    margin_mode: MarginMode = "CASH",
    leverage: Decimal | float | str = Decimal("1"),
    fx_usd_rates: dict[str, Decimal] | None = None,
    exchange: str | None = None,
) -> BacktestResult:
    """Run deterministic chronological replay with zero look-ahead bias & strict Decimal ledger."""
    if not bars:
        raise ValueError("Cannot backtest an empty bar series")
    init_cap_d = _dec(initial_capital)
    if init_cap_d <= _ZERO:
        raise ValueError("initial_capital must be positive")
    if commission_model not in SUPPORTED_COMMISSION_MODELS:
        raise ValueError(f"Unsupported commission_model '{commission_model}'")
    if tie_breaker not in {"worst_case", "ohlc_heuristic"}:
        raise ValueError("tie_breaker must be 'worst_case' or 'ohlc_heuristic'")

    slip_bps_d = _dec(slippage_bps)
    comm_pct_d = _dec(commission_pct)
    funding_bps_d = _dec(funding_rate_bps)
    leverage_d = max(_ONE, _dec(leverage))
    vol_cap_d = (
        min(_ONE, max(_ZERO, _dec(max_volume_participation)))
        if max_volume_participation is not None
        else None
    )

    ordered = sorted(
        bars,
        key=lambda item: normalize_utc_timestamp(item.timestamp, default_tz="UTC"),
    )
    clean_symbol = symbol.strip().upper()
    asset_ccy = infer_symbol_currency(clean_symbol, india_segment=india_segment)
    base_ccy = (base_currency or asset_ccy).strip().upper()
    context = StrategyContext(
        symbol=clean_symbol,
        timeframe=timeframe,
        initial_capital=init_cap_d,
        base_currency=base_ccy,
        margin_mode=margin_mode,
        exchange=exchange,
        india_segment=india_segment,
        fx_usd_rates=fx_usd_rates,
    )
    strategy.bind_context(context)
    strategy.initialize(context)

    fills: list[FillRecord] = []
    trades: list[TradeRecord] = []
    equity_curve: list[CurvePoint] = []
    equity_dec_series: list[Decimal] = []
    cash_d = init_cap_d
    positions_d: dict[str, Decimal] = {}
    avg_entries_d: dict[str, Decimal] = {}
    position_exits: dict[str, tuple[Decimal | None, Decimal | None]] = {}
    total_commission_d = _ZERO
    trade_net_pnls_d: list[Decimal] = []
    open_lot: dict[str, Decimal | int] | None = None
    next_trade_id = 1
    next_exit_order_id = -1
    last_funding_bucket: int | None = None

    def _record_sell_fill(
        *,
        order_id: int,
        bar_ts: int,
        sym: str,
        qty_d: Decimal,
        fill_px_d: Decimal,
        slip_per_unit_d: Decimal,
        order_type: str,
        fee_model_order_type: str = "MARKET",
    ) -> None:
        nonlocal cash_d, total_commission_d, open_lot, next_trade_id
        notional_d = qty_d * fill_px_d
        fee_d = calculate_commission_dec(
            commission_model,
            "SELL",
            notional_d,
            comm_pct_d,
            order_type=fee_model_order_type,
            maker_fee_bps=maker_fee_bps,
            taker_fee_bps=taker_fee_bps,
            india_segment=india_segment,
        )
        slip_cost_d = slip_per_unit_d * qty_d
        fee_base_d = convert_currency_dec(
            fee_d, asset_ccy, base_ccy, fx_usd_rates=context.ledger.fx_usd_rates
        )
        notional_base_d = convert_currency_dec(
            notional_d, asset_ccy, base_ccy, fx_usd_rates=context.ledger.fx_usd_rates
        )
        current_pos_d = positions_d.get(sym, _ZERO)
        entry_px_d = (
            open_lot["entry_price"]
            if open_lot is not None and isinstance(open_lot["entry_price"], Decimal)
            else avg_entries_d.get(sym, fill_px_d)
        )
        gross_pnl_asset_d = (fill_px_d - entry_px_d) * qty_d
        gross_pnl_base_d = convert_currency_dec(
            gross_pnl_asset_d, asset_ccy, base_ccy, fx_usd_rates=context.ledger.fx_usd_rates
        )
        if margin_mode == "CASH":
            cash_d += notional_base_d - fee_base_d
        else:
            cash_d += gross_pnl_base_d - fee_base_d
            ratio_closed = (qty_d / current_pos_d) if current_pos_d > _ZERO else _ONE
            context.ledger.release_margin(sym, ratio_closed=ratio_closed)
        remaining_d = current_pos_d - qty_d
        positions_d[sym] = remaining_d if remaining_d > _Q8 else _ZERO
        total_commission_d += fee_base_d

        fills.append(
            FillRecord(
                order_id=order_id,
                timestamp=bar_ts,
                symbol=sym,
                side="SELL",
                qty=_q(qty_d, _Q6),  # type: ignore[arg-type]
                price=_q(fill_px_d, _Q4),  # type: ignore[arg-type]
                commission=_q(fee_d, _Q4),  # type: ignore[arg-type]
                slippage_cost=_q(slip_cost_d, _Q4),  # type: ignore[arg-type]
                order_type="LIMIT" if order_type == "LIMIT" else "MARKET",
            )
        )

        entry_ts = int(open_lot["entry_time"]) if open_lot is not None else bar_ts
        entry_fee_d = (
            open_lot["entry_commission"]
            if open_lot is not None and isinstance(open_lot["entry_commission"], Decimal)
            else _ZERO
        )
        entry_slip_d = (
            open_lot["entry_slippage"]
            if open_lot is not None and isinstance(open_lot["entry_slippage"], Decimal)
            else _ZERO
        )
        gross_pnl_d = gross_pnl_base_d
        trade_fee_d = entry_fee_d + fee_base_d
        trade_slip_d = entry_slip_d + slip_cost_d
        net_pnl_d = gross_pnl_d - trade_fee_d
        trade_net_pnls_d.append(net_pnl_d)
        cost_basis_d = convert_currency_dec(
            entry_px_d * qty_d, asset_ccy, base_ccy, fx_usd_rates=context.ledger.fx_usd_rates
        )
        ret_pct_d = (net_pnl_d / cost_basis_d * _HUNDRED) if cost_basis_d > _ZERO else _ZERO

        trades.append(
            TradeRecord(
                trade_id=next_trade_id,
                symbol=sym,
                side="LONG",
                qty=_q(qty_d, _Q6),  # type: ignore[arg-type]
                entry_time=entry_ts,
                entry_price=_q(entry_px_d, _Q4),  # type: ignore[arg-type]
                exit_time=bar_ts,
                exit_price=_q(fill_px_d, _Q4),  # type: ignore[arg-type]
                gross_pnl=_q(gross_pnl_d, _Q4),  # type: ignore[arg-type]
                commission=_q(trade_fee_d, _Q4),  # type: ignore[arg-type]
                slippage_cost=_q(trade_slip_d, _Q4),  # type: ignore[arg-type]
                net_pnl=_q(net_pnl_d, _Q4),  # type: ignore[arg-type]
                return_pct=_q(ret_pct_d, _Q4),  # type: ignore[arg-type]
            )
        )
        next_trade_id += 1
        if positions_d[sym] <= _Q8:
            open_lot = None
            position_exits.pop(sym, None)

    for idx, raw_bar in enumerate(ordered):
        utc_ts = normalize_utc_timestamp(raw_bar.timestamp, default_tz="UTC")
        bar = BarEvent(
            timestamp=utc_ts,
            open=raw_bar.open,
            high=raw_bar.high,
            low=raw_bar.low,
            close=raw_bar.close,
            volume=raw_bar.volume,
            index=idx,
        )

        # 0. Evaluate active SL/TP bracket exits strictly on existing open positions (bar t > entry)
        held_qty_d = positions_d.get(clean_symbol, _ZERO)
        if held_qty_d > _Q8 and clean_symbol in position_exits:
            sl_d, tp_d = position_exits[clean_symbol]
            exit_trig = _evaluate_intrabar_exit(
                bar=bar,
                stop_loss=sl_d,
                take_profit=tp_d,
                tie_breaker=tie_breaker,
                slippage_bps=slip_bps_d,
            )
            if exit_trig is not None:
                trig_kind, trig_px_d, trig_slip_d = exit_trig
                _record_sell_fill(
                    order_id=next_exit_order_id,
                    bar_ts=bar.timestamp,
                    sym=clean_symbol,
                    qty_d=held_qty_d,
                    fill_px_d=trig_px_d,
                    slip_per_unit_d=trig_slip_d,
                    order_type="MARKET" if trig_kind == "SL" else "LIMIT",
                    fee_model_order_type="MARKET" if trig_kind == "SL" else "LIMIT",
                )
                next_exit_order_id -= 1
                context.log(f"{trig_kind} exit triggered @ {_q(trig_px_d, _Q4)} ({tie_breaker})")

        # Optional Binance Perp 8h funding-rate accrual when holding open position
        funding_bucket = utc_ts // _EIGHT_HOURS_SECS
        if (
            commission_model == "binance_perp"
            and funding_bps_d != _ZERO
            and last_funding_bucket is not None
            and funding_bucket > last_funding_bucket
        ):
            pos_now = positions_d.get(clean_symbol, _ZERO)
            if pos_now > _Q8:
                periods = Decimal(funding_bucket - last_funding_bucket)
                funding_fee_asset = (
                    pos_now * _dec(bar.close) * (funding_bps_d / _BPS_DIV) * periods
                )
                funding_fee_base = convert_currency_dec(
                    funding_fee_asset,
                    asset_ccy,
                    base_ccy,
                    fx_usd_rates=context.ledger.fx_usd_rates,
                )
                cash_d -= funding_fee_base
                total_commission_d += max(_ZERO, funding_fee_base)
        last_funding_bucket = funding_bucket

        # 1. Execute orders submitted on prior bars (t-1 or earlier) at bar t open/limit
        bar_vol_d = _dec(bar.volume)
        max_fill_cap_d: Decimal | None = (
            (bar_vol_d * vol_cap_d).quantize(_Q6, rounding=ROUND_DOWN)
            if vol_cap_d is not None and bar_vol_d > _ZERO and vol_cap_d < _ONE
            else None
        )

        still_pending: list[OrderRequest] = []
        for order in context._pending_orders:
            if order.submitted_bar_index >= idx:
                still_pending.append(order)
                continue

            filled = _try_fill_order_dec(order, bar, slip_bps_d)
            if filled is None:
                still_pending.append(order)
                continue

            fill_px_d, slip_per_unit_d = filled
            order_qty_d = _dec(order.qty)

            if (
                max_fill_cap_d is not None
                and max_fill_cap_d > _ZERO
                and order_qty_d > max_fill_cap_d
            ):
                exec_qty_d = max_fill_cap_d
                remainder_d = order_qty_d - exec_qty_d
                cap_pct = (vol_cap_d or _ZERO) * _HUNDRED
                context.log(
                    f"VOLUME CAP ({cap_pct:.1f}%): filled {exec_qty_d} "
                    f"of {order_qty_d} {order.symbol}; queued {remainder_d}."
                )
                still_pending.append(
                    order.model_copy(update={"qty": _q(remainder_d, _Q6)})
                )
            else:
                exec_qty_d = order_qty_d

            sym = order.symbol
            current_pos_d = positions_d.get(sym, _ZERO)

            if order.side == "BUY":
                notional_d = exec_qty_d * fill_px_d
                fee_d = calculate_commission_dec(
                    commission_model,
                    "BUY",
                    notional_d,
                    comm_pct_d,
                    order_type=order.order_type,
                    maker_fee_bps=maker_fee_bps,
                    taker_fee_bps=taker_fee_bps,
                    india_segment=india_segment,
                )
                notional_base_d = convert_currency_dec(
                    notional_d, asset_ccy, base_ccy, fx_usd_rates=context.ledger.fx_usd_rates
                )
                fee_base_d = convert_currency_dec(
                    fee_d, asset_ccy, base_ccy, fx_usd_rates=context.ledger.fx_usd_rates
                )

                if margin_mode == "CASH":
                    if notional_base_d + fee_base_d > cash_d:
                        fee_buffer = _ONE + max(Decimal("0.001"), comm_pct_d / _HUNDRED)
                        fill_px_base_d = convert_currency_dec(
                            fill_px_d, asset_ccy, base_ccy, fx_usd_rates=context.ledger.fx_usd_rates
                        )
                        affordable_d = cash_d / (max(_MIN_PX, fill_px_base_d) * fee_buffer)
                        if affordable_d <= _Q8:
                            context.log(
                                f"SKIP BUY {sym}: insufficient cash ({cash_d:.2f} {base_ccy})"
                            )
                            continue
                        qty_d = affordable_d.quantize(_Q6, rounding=ROUND_HALF_UP)
                        notional_d = qty_d * fill_px_d
                        fee_d = calculate_commission_dec(
                            commission_model,
                            "BUY",
                            notional_d,
                            comm_pct_d,
                            order_type=order.order_type,
                            maker_fee_bps=maker_fee_bps,
                            taker_fee_bps=taker_fee_bps,
                            india_segment=india_segment,
                        )
                        notional_base_d = convert_currency_dec(
                            notional_d,
                            asset_ccy,
                            base_ccy,
                            fx_usd_rates=context.ledger.fx_usd_rates,
                        )
                        fee_base_d = convert_currency_dec(
                            fee_d, asset_ccy, base_ccy, fx_usd_rates=context.ledger.fx_usd_rates
                        )
                    else:
                        qty_d = exec_qty_d
                    cash_d -= notional_base_d + fee_base_d
                else:
                    qty_d = exec_qty_d
                    margin_req = estimate_margin_requirement(
                        notional=notional_d,
                        margin_mode=margin_mode,
                        asset_currency=asset_ccy,
                        base_currency=base_ccy,
                        leverage=leverage_d,
                        fx_usd_rates=context.ledger.fx_usd_rates,
                    )
                    held_now_d = positions_d.get(sym, _ZERO)
                    unrl_asset = (
                        (_dec(bar.close) - avg_entries_d.get(sym, _dec(bar.close))) * held_now_d
                        if held_now_d > _ZERO
                        else _ZERO
                    )
                    unrl_base = convert_currency_dec(
                        unrl_asset, asset_ccy, base_ccy, fx_usd_rates=context.ledger.fx_usd_rates
                    )
                    free_margin = max(
                        _ZERO,
                        cash_d + unrl_base - context.ledger.total_margin_used_base(),
                    )
                    required_total = margin_req.initial_margin_base + fee_base_d
                    if required_total > free_margin:
                        context.log(
                            f"SKIP BUY {sym}: insufficient {margin_mode} margin "
                            f"(need={required_total:.2f} {base_ccy}, "
                            f"free={free_margin:.2f} {base_ccy})"
                        )
                        continue
                    context.ledger.reserve_margin(sym, margin_req.initial_margin_base)
                    cash_d -= fee_base_d

                slip_cost_d = slip_per_unit_d * qty_d
                new_pos_d = current_pos_d + qty_d
                prev_avg_d = avg_entries_d.get(sym, fill_px_d)
                avg_entry_d = (
                    ((current_pos_d * prev_avg_d) + notional_d) / new_pos_d
                    if new_pos_d > _ZERO
                    else fill_px_d
                )
                positions_d[sym] = new_pos_d
                avg_entries_d[sym] = avg_entry_d
                total_commission_d += fee_base_d

                if order.stop_loss is not None or order.take_profit is not None:
                    position_exits[sym] = (
                        _dec(order.stop_loss) if order.stop_loss is not None else None,
                        _dec(order.take_profit) if order.take_profit is not None else None,
                    )

                fills.append(
                    FillRecord(
                        order_id=order.order_id,
                        timestamp=bar.timestamp,
                        symbol=sym,
                        side="BUY",
                        qty=_q(qty_d, _Q6),  # type: ignore[arg-type]
                        price=_q(fill_px_d, _Q4),  # type: ignore[arg-type]
                        commission=_q(fee_d, _Q4),  # type: ignore[arg-type]
                        slippage_cost=_q(slip_cost_d, _Q4),  # type: ignore[arg-type]
                        order_type=order.order_type,
                    )
                )
                if open_lot is None:
                    open_lot = {
                        "entry_time": bar.timestamp,
                        "entry_price": avg_entry_d,
                        "qty": new_pos_d,
                        "entry_commission": fee_base_d,
                        "entry_slippage": slip_cost_d,
                    }
                else:
                    prev_comm = open_lot.get("entry_commission", _ZERO)
                    prev_slip = open_lot.get("entry_slippage", _ZERO)
                    open_lot = {
                        "entry_time": open_lot["entry_time"],
                        "entry_price": avg_entry_d,
                        "qty": new_pos_d,
                        "entry_commission": (
                            prev_comm if isinstance(prev_comm, Decimal) else _ZERO
                        )
                        + fee_base_d,
                        "entry_slippage": (
                            prev_slip if isinstance(prev_slip, Decimal) else _ZERO
                        )
                        + slip_cost_d,
                    }
            else:
                if current_pos_d <= _Q8:
                    context.log(f"SKIP SELL {sym}: no open long position")
                    continue
                qty_d = min(exec_qty_d, current_pos_d)
                _record_sell_fill(
                    order_id=order.order_id,
                    bar_ts=bar.timestamp,
                    sym=sym,
                    qty_d=qty_d,
                    fill_px_d=fill_px_d,
                    slip_per_unit_d=slip_per_unit_d,
                    order_type=order.order_type,
                    fee_model_order_type=order.order_type,
                )

        # Sync StrategyContext view cleanly from Decimal state
        context.cash_dec = cash_d
        context.cash = _q(cash_d, _Q8)
        context.positions_dec = dict(positions_d)
        context.positions = {k: _q(v, _Q8) for k, v in positions_d.items()}
        context.avg_entry_dec = dict(avg_entries_d)
        context.avg_entry_prices = {k: _q(v, _Q6) for k, v in avg_entries_d.items()}
        context.ledger.cash_by_currency[base_ccy] = cash_d
        context._pending_orders = still_pending

        # 2. Append completed bar t to history strictly before scheduled hooks & on_bar
        context.history.append(bar)
        context.schedule.evaluate_bar(utc_ts, context, bar)
        strategy.on_bar(context, bar)

        # 3. Mark equity at bar t close in exact Decimal base currency
        held_close_d = positions_d.get(clean_symbol, _ZERO)
        if margin_mode == "CASH":
            mark_val_base = convert_currency_dec(
                held_close_d * _dec(bar.close),
                asset_ccy,
                base_ccy,
                fx_usd_rates=context.ledger.fx_usd_rates,
            )
            mark_eq_d = cash_d + mark_val_base
        else:
            avg_c_d = avg_entries_d.get(clean_symbol, _dec(bar.close))
            unrl_c_base = convert_currency_dec(
                (_dec(bar.close) - avg_c_d) * held_close_d,
                asset_ccy,
                base_ccy,
                fx_usd_rates=context.ledger.fx_usd_rates,
            )
            mark_eq_d = cash_d + unrl_c_base
        equity_dec_series.append(mark_eq_d)
        equity_curve.append(
            CurvePoint(timestamp=bar.timestamp, value=_q(mark_eq_d, _Q4))  # type: ignore[arg-type]
        )

    # Pure Decimal Tear-Sheet Analytics
    peak_d = _ZERO
    max_drawdown_pct_d = _ZERO
    drawdown_series: list[CurvePoint] = []
    for idx_pt, eq_d in enumerate(equity_dec_series):
        if eq_d > peak_d:
            peak_d = eq_d
        dd_pct_d = (
            ((peak_d - eq_d) / peak_d * _HUNDRED) if peak_d > _ZERO else _ZERO
        )
        if dd_pct_d > max_drawdown_pct_d:
            max_drawdown_pct_d = dd_pct_d
        drawdown_series.append(
            CurvePoint(
                timestamp=equity_curve[idx_pt].timestamp,
                value=_q(-dd_pct_d, _Q4),
            )
        )

    final_equity_d = equity_dec_series[-1]
    net_profit_d = final_equity_d - init_cap_d
    total_return_pct_d = (final_equity_d / init_cap_d - _ONE) * _HUNDRED

    elapsed_seconds = max(0, equity_curve[-1].timestamp - equity_curve[0].timestamp)
    elapsed_years_d = Decimal(elapsed_seconds) / Decimal("31557600")
    if final_equity_d <= _ZERO:
        cagr_pct_d = Decimal("-100")
    elif elapsed_years_d >= (_ONE / Decimal("365.25")):
        ratio_d = final_equity_d / init_cap_d
        if ratio_d > _ZERO:
            try:
                cagr_pct_d = ((ratio_d.ln() / elapsed_years_d).exp() - _ONE) * _HUNDRED
            except (Overflow, InvalidOperation):
                cagr_pct_d = Decimal("999999.9999")
        else:
            cagr_pct_d = Decimal("-100")
    else:
        cagr_pct_d = total_return_pct_d

    returns_d: list[Decimal] = []
    for i in range(1, len(equity_dec_series)):
        prev_eq = equity_dec_series[i - 1]
        if prev_eq > _ZERO:
            returns_d.append((equity_dec_series[i] - prev_eq) / prev_eq)

    periods_per_year_d = _dec(_PERIODS_PER_YEAR.get(timeframe, 252.0))
    sqrt_ppy_d = dec_sqrt(periods_per_year_d)

    if len(returns_d) > 1:
        n_ret = Decimal(len(returns_d))
        mean_ret_d = sum(returns_d, _ZERO) / n_ret
        var_ret_d = sum(((r - mean_ret_d) ** 2 for r in returns_d), _ZERO) / Decimal(
            len(returns_d) - 1
        )
        std_ret_d = dec_sqrt(var_ret_d)
        sharpe_ratio_d = (
            (mean_ret_d / std_ret_d * sqrt_ppy_d)
            if std_ret_d > Decimal("1e-12")
            else _ZERO
        )

        downside_sq_d = sum(
            ((min(r, _ZERO)) ** 2 for r in returns_d),
            _ZERO,
        ) / n_ret
        downside_rms_d = dec_sqrt(downside_sq_d)
        sortino_ratio_d = (
            (mean_ret_d / downside_rms_d * sqrt_ppy_d)
            if downside_rms_d > Decimal("1e-12")
            else _ZERO
        )
    else:
        sharpe_ratio_d = _ZERO
        sortino_ratio_d = _ZERO

    wins_count = sum(1 for pnl in trade_net_pnls_d if pnl > _ZERO)
    win_rate_pct_d = (
        (Decimal(wins_count) / Decimal(len(trades)) * _HUNDRED) if trades else _ZERO
    )
    gross_profit_d = sum((pnl for pnl in trade_net_pnls_d if pnl > _ZERO), _ZERO)
    gross_loss_d = abs(sum((pnl for pnl in trade_net_pnls_d if pnl < _ZERO), _ZERO))
    profit_factor_d = (
        (gross_profit_d / gross_loss_d)
        if gross_loss_d > Decimal("1e-9")
        else (gross_profit_d if gross_profit_d > _ZERO else _ZERO)
    )

    metrics = BacktestMetrics(
        initial_capital=_q(init_cap_d, _Q2),
        final_equity=_q(final_equity_d, _Q2),
        net_profit=_q(net_profit_d, _Q2),
        total_return_pct=_q(total_return_pct_d, _Q4),
        cagr_pct=_q(cagr_pct_d, _Q4),
        sharpe_ratio=_q(sharpe_ratio_d, _Q4),
        sortino_ratio=_q(sortino_ratio_d, _Q4),
        max_drawdown_pct=_q(max_drawdown_pct_d, _Q4),
        win_rate_pct=_q(win_rate_pct_d, _Q2),
        profit_factor=_q(profit_factor_d, _Q4),
        total_trades=len(trades),
        total_fills=len(fills),
        total_commission=_q(total_commission_d, _Q4),
    )

    return BacktestResult(
        symbol=clean_symbol,
        timeframe=timeframe,
        commission_model=commission_model,
        slippage_bps=_q(slip_bps_d, _Q4),
        metrics=metrics,
        equity_curve=equity_curve,
        drawdown_series=drawdown_series,
        trades=trades,
        fills=fills,
        logs=context.logs,
    )

"""Write-ahead order intents, deterministic clientOrderId generation, and Decimal reconciler."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..brokers.base import (
    BaseBroker,
    BrokerError,
    BrokerOrderRequest,
    BrokerOrderResult,
    BrokerTimeoutError,
)
from ..risk.models import OrderIntent, RiskAuditLog

logger = logging.getLogger("quantloom.execution.reconciler")

IST_ZONE = ZoneInfo("Asia/Kolkata")
QTY_TOLERANCE = Decimal("0.000001")
CASH_TOLERANCE = Decimal("0.01")


class OrderIntentError(RuntimeError):
    """Raised when write-ahead order intent persistence or duplicate guard rejects dispatch."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"[{code}] {message}")


def to_decimal(value: Any, *, default: Decimal = Decimal("0")) -> Decimal:
    """Safely convert values into exact Decimal without float intermediate math."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return default


def generate_client_order_id(run_id: str, seq: int, payload: str | dict[str, Any]) -> str:
    """Return a deterministic clientOrderId <= 36 chars: QL_<run6>_<seq>_<hash4>."""
    clean_run = re.sub(r"[^A-Za-z0-9]", "", run_id or "manual").upper()
    run6 = (clean_run[-6:] if len(clean_run) >= 6 else clean_run).rjust(6, "0")
    canonical = (
        json.dumps(payload, sort_keys=True, separators=(",", ":"))
        if isinstance(payload, dict)
        else str(payload)
    )
    digest = hashlib.sha256(f"{run6}:{seq}:{canonical}".encode()).hexdigest()[:4].upper()
    candidate = f"QL_{run6}_{max(0, int(seq))}_{digest}"
    return candidate[:36]


def is_ist_market_hours(now_ist: datetime | None = None) -> bool:
    """Return True during NSE/BSE continuous market hours 09:15-15:25 IST on weekdays."""
    current = (now_ist or datetime.now(IST_ZONE)).astimezone(IST_ZONE)
    if current.weekday() >= 5:
        return False
    hhmm = current.hour * 100 + current.minute
    return 915 <= hhmm <= 1525


class OrderIntentManager:
    """Write-ahead ledger preventing duplicate broker dispatch across retries and timeouts."""

    def __init__(self, *, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory
        self._seq_counter = 0

    def next_client_order_id(
        self,
        *,
        run_id: str,
        order: BrokerOrderRequest,
        seq: int | None = None,
    ) -> str:
        if order.client_order_id:
            clean = re.sub(r"[^A-Za-z0-9_]", "_", order.client_order_id.strip())
            if clean:
                return clean[:36]
        self._seq_counter += 1
        use_seq = self._seq_counter if seq is None else int(seq)
        payload = {
            "symbol": order.symbol.strip().upper(),
            "side": order.side,
            "order_type": order.order_type,
            "qty": str(to_decimal(order.qty)),
            "price": str(to_decimal(order.price)) if order.price is not None else None,
        }
        return generate_client_order_id(run_id, use_seq, payload)

    async def dispatch_with_intent(
        self,
        *,
        broker: BaseBroker,
        broker_id: str,
        order: BrokerOrderRequest,
        run_id: str = "manual",
        seq: int | None = None,
    ) -> BrokerOrderResult:
        """Persist PENDING_DISPATCH before venue call and resolve timeouts safely."""
        client_id = self.next_client_order_id(run_id=run_id, order=order, seq=seq)
        qty_dec = to_decimal(order.qty)
        price_dec = to_decimal(order.price) if order.price is not None else None

        async with self.session_factory() as session:
            existing = await session.scalar(
                select(OrderIntent).where(OrderIntent.client_order_id == client_id)
            )
            if existing is not None:
                if existing.status == "UNKNOWN_SUBMIT_STATE":
                    resolved = await self._resolve_unknown_locked(
                        session=session,
                        broker=broker,
                        intent=existing,
                    )
                    if resolved is not None:
                        return resolved
                active_states = {
                    "PENDING_DISPATCH",
                    "SUBMITTED",
                    "FILLED",
                    "PARTIALLY_FILLED",
                }
                if existing.status in active_states:
                    raise OrderIntentError(
                        "DUPLICATE_ORDER_INTENT",
                        f"Order intent {client_id} already exists in state {existing.status}.",
                    )

            intent = OrderIntent(
                client_order_id=client_id,
                run_id=run_id,
                broker_id=broker_id,
                symbol=order.symbol.strip().upper(),
                side=order.side,
                order_type=order.order_type,
                qty_str=str(qty_dec),
                price_str=str(price_dec) if price_dec is not None else None,
                status="PENDING_DISPATCH",
                before_snapshot=json.dumps(
                    {"client_order_id": client_id, "qty": str(qty_dec), "side": order.side}
                ),
            )
            session.add(intent)
            await session.commit()
            intent_id = intent.id

        dispatched_order = order.model_copy(update={"client_order_id": client_id})
        try:
            result = await broker.place_order(dispatched_order)
        except (TimeoutError, BrokerTimeoutError) as exc:
            async with self.session_factory() as session:
                row = await session.get(OrderIntent, intent_id)
                if row is not None:
                    row.status = "UNKNOWN_SUBMIT_STATE"
                    row.last_error = str(exc)
                    await session.commit()
                    resolved = await self._resolve_unknown_locked(
                        session=session,
                        broker=broker,
                        intent=row,
                    )
                    if resolved is not None:
                        return resolved
            raise BrokerTimeoutError(
                f"Order {client_id} timed out and transitioned to UNKNOWN_SUBMIT_STATE: {exc}"
            ) from exc
        except BrokerError as exc:
            async with self.session_factory() as session:
                row = await session.get(OrderIntent, intent_id)
                if row is not None:
                    row.status = "REJECTED"
                    row.last_error = str(exc)
                    await session.commit()
            raise

        mapped_status = "SUBMITTED"
        if result.status == "FILLED":
            mapped_status = "FILLED"
        elif result.status == "PARTIALLY_FILLED":
            mapped_status = "PARTIALLY_FILLED"
        elif result.status == "CANCELLED":
            mapped_status = "CANCELLED"
        elif result.status == "REJECTED":
            mapped_status = "REJECTED"

        async with self.session_factory() as session:
            row = await session.get(OrderIntent, intent_id)
            if row is not None:
                row.status = mapped_status
                row.broker_order_id = result.order_id
                row.filled_qty_str = str(to_decimal(result.filled_qty))
                row.after_snapshot = json.dumps(
                    {
                        "broker_order_id": result.order_id,
                        "status": result.status,
                        "filled_qty": str(to_decimal(result.filled_qty)),
                    }
                )
                await session.commit()

        return result.model_copy(update={"client_order_id": result.client_order_id or client_id})

    async def _resolve_unknown_locked(
        self,
        *,
        session: AsyncSession,
        broker: BaseBroker,
        intent: OrderIntent,
    ) -> BrokerOrderResult | None:
        try:
            venue_order = await broker.get_order_by_client_id(
                intent.client_order_id,
                symbol=intent.symbol,
            )
        except Exception as exc:
            logger.warning("Failed to query unknown intent %s: %s", intent.client_order_id, exc)
            return None

        if venue_order is None:
            return None

        intent.broker_order_id = venue_order.order_id
        intent.filled_qty_str = str(to_decimal(venue_order.filled_qty))
        intent.status = "FILLED" if venue_order.status == "FILLED" else "SUBMITTED"
        intent.after_snapshot = json.dumps(
            {
                "resolved_from_venue": True,
                "broker_order_id": venue_order.order_id,
                "status": venue_order.status,
            }
        )
        await session.commit()
        return venue_order


class ExecutionReconciler:
    """Periodic and startup Decimal reconciler across open orders, fills, positions, and cash."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        active_brokers: dict[str, BaseBroker],
        qty_tolerance: Decimal = QTY_TOLERANCE,
        cash_tolerance: Decimal = CASH_TOLERANCE,
    ) -> None:
        self.session_factory = session_factory
        self.active_brokers = active_brokers
        self.qty_tolerance = qty_tolerance
        self.cash_tolerance = cash_tolerance
        self.drifted: bool = False
        self.state: str = "SYNCED"
        self.last_checked_at: str | None = None
        self.discrepancies: list[dict[str, str]] = []
        self.paused_runs: list[str] = []
        self.expected_cash_by_broker: dict[str, Decimal] = {}
        self.expected_positions_by_broker: dict[str, dict[str, Decimal]] = {}
        self._pause_callbacks: list[Any] = []
        self._alert_callbacks: list[Any] = []

    def register_pause_callback(self, cb: Any) -> None:
        if cb not in self._pause_callbacks:
            self._pause_callbacks.append(cb)

    def register_alert_callback(self, cb: Any) -> None:
        if cb not in self._alert_callbacks:
            self._alert_callbacks.append(cb)

    def status_snapshot(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "drifted": self.drifted,
            "last_checked_at": self.last_checked_at,
            "discrepancies": list(self.discrepancies),
            "paused_runs": list(self.paused_runs),
        }

    async def reconcile_all(
        self,
        *,
        brokers: dict[str, BaseBroker] | None = None,
        trigger: str = "scheduled",
    ) -> dict[str, Any]:
        target_brokers = brokers if brokers is not None else self.active_brokers
        discrepancies: list[dict[str, str]] = []
        before_snap: dict[str, Any] = {}
        after_snap: dict[str, Any] = {}

        async with self.session_factory() as session:
            open_states = [
                "PENDING_DISPATCH",
                "SUBMITTED",
                "PARTIALLY_FILLED",
                "UNKNOWN_SUBMIT_STATE",
            ]
            open_intents = (
                await session.scalars(
                    select(OrderIntent).where(OrderIntent.status.in_(open_states))
                )
            ).all()

            for broker_id, broker in target_brokers.items():
                try:
                    venue_orders = await broker.get_open_orders()
                    venue_positions = await broker.get_positions()
                    venue_balances = await broker.get_balances()
                except Exception as exc:
                    logger.warning("Reconciler failed querying broker %s: %s", broker_id, exc)
                    continue

                venue_by_cid = {
                    o.client_order_id: o for o in venue_orders if o.client_order_id
                }
                venue_by_oid = {o.order_id: o for o in venue_orders if o.order_id}
                local_intents = [i for i in open_intents if i.broker_id == broker_id]
                tracked_pos = self.expected_positions_by_broker.get(broker_id, {})

                before_snap[broker_id] = {
                    "local_open_intents": len(local_intents),
                    "expected_positions": {k: str(v) for k, v in tracked_pos.items()},
                }
                after_snap[broker_id] = {
                    "venue_open_orders": len(venue_orders),
                    "venue_positions": {
                        p.symbol.upper(): str(
                            to_decimal(p.qty)
                            if p.side == "LONG"
                            else -to_decimal(p.qty)
                        )
                        for p in venue_positions
                    },
                }

                # 1. Compare local active intents against venue working orders
                for intent in local_intents:
                    if intent.status == "UNKNOWN_SUBMIT_STATE":
                        discrepancies.append(
                            {
                                "broker_id": broker_id,
                                "kind": "UNKNOWN_ORDER_INTENT",
                                "symbol": intent.symbol,
                                "detail": (
                                    f"Intent {intent.client_order_id} "
                                    "in UNKNOWN_SUBMIT_STATE."
                                ),
                            }
                        )
                        continue
                    match = venue_by_cid.get(intent.client_order_id) or (
                        venue_by_oid.get(intent.broker_order_id) if intent.broker_order_id else None
                    )
                    if match is None and intent.status in {"SUBMITTED", "PARTIALLY_FILLED"}:
                        discrepancies.append(
                            {
                                "broker_id": broker_id,
                                "kind": "MISSING_VENUE_ORDER",
                                "symbol": intent.symbol,
                                "detail": (
                                    f"Local intent {intent.client_order_id} "
                                    "missing from venue working orders."
                                ),
                            }
                        )
                    elif match is not None:
                        local_filled = to_decimal(intent.filled_qty_str)
                        venue_filled = to_decimal(match.filled_qty)
                        if abs(venue_filled - local_filled) > self.qty_tolerance:
                            discrepancies.append(
                                {
                                    "broker_id": broker_id,
                                    "kind": "FILL_QTY_DRIFT",
                                    "symbol": intent.symbol,
                                    "detail": (
                                        f"Intent {intent.client_order_id} filled "
                                        f"local={local_filled} vs venue={venue_filled}."
                                    ),
                                }
                            )

                # 2. Check untracked venue working orders
                known_cids = {i.client_order_id for i in open_intents if i.broker_id == broker_id}
                known_oids = {
                    i.broker_order_id
                    for i in open_intents
                    if i.broker_id == broker_id and i.broker_order_id
                }
                for vo in venue_orders:
                    if (
                        (vo.client_order_id and vo.client_order_id not in known_cids)
                        or (not vo.client_order_id and vo.order_id not in known_oids)
                    ):
                        discrepancies.append(
                            {
                                "broker_id": broker_id,
                                "kind": "UNTRACKED_VENUE_ORDER",
                                "symbol": vo.symbol,
                                "detail": (
                                    f"Venue order {vo.order_id} ({vo.side} {vo.qty}) "
                                    "not in local intents."
                                ),
                            }
                        )

                # 3. Position drift check (Decimal math)
                venue_pos_map: dict[str, Decimal] = {}
                for pos in venue_positions:
                    signed_qty = (
                        to_decimal(pos.qty) if pos.side == "LONG" else -to_decimal(pos.qty)
                    )
                    key = pos.symbol.strip().upper()
                    venue_pos_map[key] = venue_pos_map.get(key, Decimal("0")) + signed_qty

                if broker_id not in self.expected_positions_by_broker:
                    # First observation: record baseline unless local intents already exist
                    if trigger == "startup" and not local_intents and not venue_orders:
                        self.expected_positions_by_broker[broker_id] = dict(venue_pos_map)
                        expected_pos = venue_pos_map
                    else:
                        expected_pos = venue_pos_map
                else:
                    expected_pos = self.expected_positions_by_broker[broker_id]

                for sym in sorted(set(expected_pos) | set(venue_pos_map)):
                    local_q = expected_pos.get(sym, Decimal("0"))
                    venue_q = venue_pos_map.get(sym, Decimal("0"))
                    if abs(local_q - venue_q) > self.qty_tolerance:
                        discrepancies.append(
                            {
                                "broker_id": broker_id,
                                "kind": "POSITION_QTY_DRIFT",
                                "symbol": sym,
                                "detail": f"Expected qty {local_q} vs venue {venue_q}.",
                            }
                        )

                # 4. Available cash drift check (Decimal math)
                if broker_id in self.expected_cash_by_broker:
                    expected_cash = self.expected_cash_by_broker[broker_id]
                    venue_cash = sum(
                        (to_decimal(b.free) for b in venue_balances),
                        start=Decimal("0"),
                    )
                    if abs(expected_cash - venue_cash) > self.cash_tolerance:
                        discrepancies.append(
                            {
                                "broker_id": broker_id,
                                "kind": "CASH_BALANCE_DRIFT",
                                "symbol": "CASH",
                                "detail": f"Expected cash {expected_cash} vs venue {venue_cash}.",
                            }
                        )

            now = datetime.now(UTC)
            self.last_checked_at = now.isoformat()
            self.discrepancies = discrepancies

            if discrepancies:
                self.drifted = True
                self.state = "DRIFT"
                paused_ids: list[str] = []
                for cb in self._pause_callbacks:
                    try:
                        res = await cb("PAUSED_DRIFT")
                        if isinstance(res, list):
                            paused_ids.extend(str(r) for r in res)
                    except Exception as exc:
                        logger.warning("Drift pause callback error: %s", exc)
                self.paused_runs = paused_ids

                audit = RiskAuditLog(
                    event_type="RECONCILIATION_DRIFT",
                    actor="reconciler",
                    details=json.dumps(
                        {
                            "trigger": trigger,
                            "before": before_snap,
                            "after": after_snap,
                            "discrepancies": discrepancies,
                            "paused_runs": paused_ids,
                        }
                    ),
                )
                session.add(audit)
                await session.commit()
                for alert_cb in self._alert_callbacks:
                    try:
                        await alert_cb(
                            "PAUSED_DRIFT",
                            f"Reconciliation drift detected ({len(discrepancies)} mismatch(es)).",
                        )
                    except Exception as exc:
                        logger.warning("Reconciler alert callback error: %s", exc)
            else:
                if not self.drifted:
                    self.state = "SYNCED"

        return self.status_snapshot()

    async def sync_from_venue(
        self,
        *,
        brokers: dict[str, BaseBroker] | None = None,
    ) -> dict[str, Any]:
        """Re-align expected positions/cash & open intents to venue state and clear drift lock."""
        target_brokers = brokers if brokers is not None else self.active_brokers
        async with self.session_factory() as session:
            for broker_id, broker in target_brokers.items():
                try:
                    venue_orders = await broker.get_open_orders()
                    venue_positions = await broker.get_positions()
                    venue_balances = await broker.get_balances()
                except Exception as exc:
                    logger.warning("Sync failed querying broker %s: %s", broker_id, exc)
                    continue

                venue_by_cid = {o.client_order_id: o for o in venue_orders if o.client_order_id}
                open_intents = (
                    await session.scalars(
                        select(OrderIntent).where(
                            OrderIntent.broker_id == broker_id,
                            OrderIntent.status.in_(
                                [
                                    "PENDING_DISPATCH",
                                    "SUBMITTED",
                                    "PARTIALLY_FILLED",
                                    "UNKNOWN_SUBMIT_STATE",
                                ]
                            ),
                        )
                    )
                ).all()
                for intent in open_intents:
                    match = venue_by_cid.get(intent.client_order_id)
                    if match is None:
                        intent.status = "CANCELLED"
                    else:
                        intent.broker_order_id = match.order_id
                        intent.filled_qty_str = str(to_decimal(match.filled_qty))
                        intent.status = "FILLED" if match.status == "FILLED" else "SUBMITTED"

                pos_map: dict[str, Decimal] = {}
                for pos in venue_positions:
                    signed_qty = (
                        to_decimal(pos.qty) if pos.side == "LONG" else -to_decimal(pos.qty)
                    )
                    key = pos.symbol.strip().upper()
                    pos_map[key] = pos_map.get(key, Decimal("0")) + signed_qty
                self.expected_positions_by_broker[broker_id] = pos_map
                if broker_id in self.expected_cash_by_broker or venue_balances:
                    self.expected_cash_by_broker[broker_id] = sum(
                        (to_decimal(b.free) for b in venue_balances),
                        start=Decimal("0"),
                    )

            self.drifted = False
            self.state = "SYNCED"
            self.discrepancies = []
            self.paused_runs = []
            self.last_checked_at = datetime.now(UTC).isoformat()

            session.add(
                RiskAuditLog(
                    event_type="RECONCILIATION_SYNCED",
                    actor="operator",
                    details="Operator resynchronized local execution state to venue truth.",
                )
            )
            await session.commit()

        return self.status_snapshot()

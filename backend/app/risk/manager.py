from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import time
from collections import deque
from datetime import UTC, date, datetime
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..accounts.audit import GENESIS_HASH
from ..brokers.base import BaseBroker, BrokerOrderRequest
from ..quant.decimal_utils import Q2, Q8, ZERO, dec, json_num
from .models import RiskAuditLog, RiskConfig


def compute_risk_audit_hash(
    *,
    prev_hash: str,
    event_type: str,
    actor: str,
    broker_id: str | None,
    details: str,
    cancelled_orders: int,
    flattened_positions: int,
    created_at: datetime,
) -> str:
    """Compute canonical SHA-256 digest chaining each RiskAuditLog row to the previous entry."""
    aware = (
        created_at.replace(tzinfo=UTC)
        if created_at.tzinfo is None
        else created_at.astimezone(UTC)
    )
    payload = {
        "prev_hash": prev_hash,
        "event_type": event_type,
        "actor": actor,
        "broker_id": broker_id,
        "details": details,
        "cancelled_orders": int(cancelled_orders),
        "flattened_positions": int(flattened_positions),
        "created_at": aware.isoformat(),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def append_risk_audit(
    session: AsyncSession,
    *,
    event_type: str,
    actor: str,
    details: str,
    broker_id: str | None = None,
    cancelled_orders: int = 0,
    flattened_positions: int = 0,
    created_at: datetime | None = None,
) -> RiskAuditLog:
    now = created_at or datetime.now(UTC)
    last = await session.scalar(select(RiskAuditLog).order_by(RiskAuditLog.id.desc()).limit(1))
    prev_hash = (last.entry_hash or GENESIS_HASH) if last is not None else GENESIS_HASH
    entry_hash = compute_risk_audit_hash(
        prev_hash=prev_hash,
        event_type=event_type,
        actor=actor,
        broker_id=broker_id,
        details=details,
        cancelled_orders=cancelled_orders,
        flattened_positions=flattened_positions,
        created_at=now,
    )
    row = RiskAuditLog(
        event_type=event_type,
        actor=actor,
        broker_id=broker_id,
        details=details,
        cancelled_orders=cancelled_orders,
        flattened_positions=flattened_positions,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
        created_at=now,
    )
    session.add(row)
    await session.flush()
    return row


async def verify_risk_audit_chain(session: AsyncSession) -> dict[str, Any]:
    """Verify hash-chain integrity across all chained RiskAuditLog records."""
    rows = list((await session.scalars(select(RiskAuditLog).order_by(RiskAuditLog.id.asc()))).all())
    expected_prev = GENESIS_HASH
    checked = 0
    for row in rows:
        if not row.entry_hash:
            continue
        checked += 1
        if row.prev_hash != expected_prev:
            return {
                "valid": False,
                "checked": checked,
                "broken_id": row.id,
                "reason": "prev_hash mismatch",
            }
        recomputed = compute_risk_audit_hash(
            prev_hash=row.prev_hash,
            event_type=row.event_type,
            actor=row.actor,
            broker_id=row.broker_id,
            details=row.details,
            cancelled_orders=row.cancelled_orders,
            flattened_positions=row.flattened_positions,
            created_at=row.created_at,
        )
        if recomputed != row.entry_hash:
            return {
                "valid": False,
                "checked": checked,
                "broken_id": row.id,
                "reason": "entry_hash mismatch",
            }
        expected_prev = row.entry_hash

    return {
        "valid": True,
        "checked": checked,
        "broken_id": None,
        "head_hash": expected_prev,
    }


class RiskViolationError(ValueError):
    """Raised when pre-trade risk guardrails or Kill Switch block an order."""

    def __init__(self, rule: str, message: str) -> None:
        self.rule = rule
        super().__init__(f"[{rule}] {message}")


class RiskLimitsSchema(BaseModel):
    max_order_qty: float
    max_order_notional: float
    max_daily_loss: float
    max_orders_per_sec: int
    max_orders_per_day: int
    duplicate_debounce_seconds: float
    kill_switch_engaged: bool
    trading_halted: bool = False


class RiskManager:
    """Mandatory pre-trade risk middleware and Emergency Kill Switch controller."""

    def __init__(self, *, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory
        self._lock = asyncio.Lock()
        self._recent_order_times: deque[float] = deque()
        self._daily_date: date = datetime.now(UTC).date()
        self._daily_order_count: int = 0
        self._recent_fingerprints: dict[tuple[Any, ...], float] = {}

    async def _ensure_config_locked(self, session: AsyncSession) -> RiskConfig:
        cfg = await session.get(RiskConfig, "default")
        if cfg is None:
            cfg = RiskConfig(id="default")
            session.add(cfg)
            await session.flush()
        return cfg

    async def get_limits(self) -> RiskLimitsSchema:
        async with self._lock, self.session_factory() as session:
            cfg = await self._ensure_config_locked(session)
            await session.commit()
            return RiskLimitsSchema(
                max_order_qty=cfg.max_order_qty,
                max_order_notional=cfg.max_order_notional,
                max_daily_loss=cfg.max_daily_loss,
                max_orders_per_sec=cfg.max_orders_per_sec,
                max_orders_per_day=cfg.max_orders_per_day,
                duplicate_debounce_seconds=cfg.duplicate_debounce_seconds,
                kill_switch_engaged=cfg.kill_switch_engaged,
                trading_halted=cfg.trading_halted,
            )

    async def update_limits(
        self,
        *,
        max_order_qty: float | None = None,
        max_order_notional: float | None = None,
        max_daily_loss: float | None = None,
        max_orders_per_sec: int | None = None,
        max_orders_per_day: int | None = None,
        duplicate_debounce_seconds: float | None = None,
    ) -> RiskLimitsSchema:
        async with self._lock, self.session_factory() as session:
            cfg = await self._ensure_config_locked(session)
            if max_order_qty is not None:
                cfg.max_order_qty = json_num(dec(max_order_qty), places=Q8)
            if max_order_notional is not None:
                cfg.max_order_notional = json_num(dec(max_order_notional), places=Q2)
            if max_daily_loss is not None:
                cfg.max_daily_loss = json_num(dec(max_daily_loss), places=Q2)
            if max_orders_per_sec is not None:
                cfg.max_orders_per_sec = int(max_orders_per_sec)
            if max_orders_per_day is not None:
                cfg.max_orders_per_day = int(max_orders_per_day)
            if duplicate_debounce_seconds is not None:
                cfg.duplicate_debounce_seconds = json_num(
                    dec(duplicate_debounce_seconds), places=Q2
                )

            await append_risk_audit(
                session,
                event_type="LIMITS_UPDATED",
                actor="operator",
                details=(
                    f"Updated limits: qty<={cfg.max_order_qty}, "
                    f"notional<={cfg.max_order_notional}, "
                    f"daily_loss<={cfg.max_daily_loss}, "
                    f"rate<={cfg.max_orders_per_sec}/s, day<={cfg.max_orders_per_day}."
                ),
            )
            await session.commit()
            return RiskLimitsSchema(
                max_order_qty=cfg.max_order_qty,
                max_order_notional=cfg.max_order_notional,
                max_daily_loss=cfg.max_daily_loss,
                max_orders_per_sec=cfg.max_orders_per_sec,
                max_orders_per_day=cfg.max_orders_per_day,
                duplicate_debounce_seconds=cfg.duplicate_debounce_seconds,
                kill_switch_engaged=cfg.kill_switch_engaged,
                trading_halted=cfg.trading_halted,
            )

    async def validate_live_order(
        self,
        *,
        broker_id: str,
        order: BrokerOrderRequest,
        reference_price: float,
        current_daily_pnl: float = 0.0,
    ) -> None:
        """Intercept and enforce all pre-trade risk guardrails before broker dispatch."""
        now_mono = time.monotonic()
        today = datetime.now(UTC).date()
        order_qty_d = dec(order.qty)
        ref_px_d = max(ZERO, dec(reference_price))
        notional_d = order_qty_d * ref_px_d
        daily_pnl_d = dec(current_daily_pnl)

        async with self._lock, self.session_factory() as session:
            cfg = await self._ensure_config_locked(session)

            if today != self._daily_date:
                self._daily_date = today
                self._daily_order_count = 0

            async def _reject(rule: str, msg: str) -> None:
                await append_risk_audit(
                    session,
                    event_type="ORDER_BLOCKED",
                    actor="risk_manager",
                    broker_id=broker_id,
                    details=f"{order.side} {order.qty} {order.symbol} blocked by {rule}: {msg}",
                )
                await session.commit()
                raise RiskViolationError(rule, msg)

            if cfg.kill_switch_engaged or cfg.trading_halted:
                await _reject("KILL_SWITCH", "Emergency Kill Switch is engaged (trading halted).")

            if order_qty_d > dec(cfg.max_order_qty):
                await _reject(
                    "MAX_QTY",
                    f"Order qty {order.qty} exceeds max_order_qty {cfg.max_order_qty}.",
                )

            if notional_d > dec(cfg.max_order_notional):
                max_not_d = dec(cfg.max_order_notional)
                await _reject(
                    "MAX_NOTIONAL",
                    f"Order notional {notional_d:.2f} exceeds cap {max_not_d:.2f}.",
                )

            if daily_pnl_d <= -abs(dec(cfg.max_daily_loss)):
                await _reject(
                    "MAX_DAILY_LOSS",
                    f"Daily PnL {daily_pnl_d:.2f} breached max daily loss "
                    f"-{abs(dec(cfg.max_daily_loss)):.2f}.",
                )

            # Prune sliding 1-second window
            while self._recent_order_times and now_mono - self._recent_order_times[0] >= 1.0:
                self._recent_order_times.popleft()

            if len(self._recent_order_times) >= cfg.max_orders_per_sec:
                await _reject(
                    "RATE_LIMIT_SEC",
                    f"Exceeded {cfg.max_orders_per_sec} orders/second risk cap.",
                )

            if self._daily_order_count >= cfg.max_orders_per_day:
                await _reject(
                    "DAILY_ORDER_CAP",
                    f"Reached max {cfg.max_orders_per_day} orders/day cap.",
                )

            fingerprint = (
                broker_id.lower(),
                order.symbol.strip().upper(),
                order.side,
                order.order_type.upper(),
                round(order.qty, 8),
                round(order.price or 0.0, 8),
            )
            last_seen = self._recent_fingerprints.get(fingerprint)
            if last_seen is not None and now_mono - last_seen < cfg.duplicate_debounce_seconds:
                await _reject(
                    "DUPLICATE_DEBOUNCE",
                    f"Duplicate order inside {cfg.duplicate_debounce_seconds:.1f}s window.",
                )

            # Passed all guardrails -> record execution counters
            self._recent_order_times.append(now_mono)
            self._daily_order_count += 1
            self._recent_fingerprints[fingerprint] = now_mono
            # Trim expired debounce fingerprints cleanly
            expired = [
                k
                for k, ts in self._recent_fingerprints.items()
                if now_mono - ts > max(30.0, cfg.duplicate_debounce_seconds * 2)
            ]
            for key in expired:
                self._recent_fingerprints.pop(key, None)

            await session.commit()

    async def engage_kill_switch(
        self,
        *,
        reason: str = "Operator emergency halt",
        flatten_positions: bool = False,
        confirm_flatten: bool = False,
        active_brokers: dict[str, BaseBroker] | None = None,
        open_broker_orders: list[tuple[str, str, str | None]] | None = None,
        extra_cancelled_count: int = 0,
    ) -> dict[str, Any]:
        """Halt trading, cancel open orders, optionally flatten positions, and write audit log."""
        if flatten_positions and not confirm_flatten:
            raise RiskViolationError(
                "CONFIRM_FLATTEN_REQUIRED",
                "Position flattening requires explicit double-confirmation (confirm_flatten=True).",
            )

        cancelled = int(extra_cancelled_count)
        flattened = 0
        brokers_map = active_brokers or {}

        for broker_id, order_id, symbol in open_broker_orders or []:
            broker = brokers_map.get(broker_id)
            if broker is None:
                continue
            for attempt in range(3):
                try:
                    await broker.cancel_order(order_id, symbol=symbol)
                    cancelled += 1
                    break
                except Exception:
                    if attempt < 2:
                        await asyncio.sleep(0.05 * (2**attempt))

        if flatten_positions and confirm_flatten:
            for _broker_id, broker in brokers_map.items():
                try:
                    positions = await broker.get_positions()
                except Exception:
                    continue
                for pos in positions:
                    if pos.qty <= 0:
                        continue
                    close_side: Literal["BUY", "SELL"] = "SELL" if pos.side == "LONG" else "BUY"
                    with contextlib.suppress(Exception):
                        await broker.place_order(
                            BrokerOrderRequest(
                                symbol=pos.symbol,
                                side=close_side,
                                order_type="MARKET",
                                qty=pos.qty,
                                product=pos.product or "MIS",
                                exchange_segment=pos.exchange_segment or "nse_cm",
                            )
                        )
                        flattened += 1

        now = datetime.now(UTC)
        async with self._lock, self.session_factory() as session:
            cfg = await self._ensure_config_locked(session)
            cfg.kill_switch_engaged = True
            cfg.trading_halted = True
            audit = await append_risk_audit(
                session,
                event_type="POSITIONS_FLATTENED" if flatten_positions else "KILL_SWITCH_ENGAGED",
                actor="operator",
                details=f"{reason} (cancelled={cancelled}, flattened={flattened})",
                cancelled_orders=cancelled,
                flattened_positions=flattened,
                created_at=now,
            )
            await session.commit()
            await session.refresh(audit)

        return {
            "halted": True,
            "cancelled_orders": cancelled,
            "flattened_positions": flattened,
            "audit_log_id": audit.id,
            "timestamp": now.isoformat(),
            "message": f"Emergency Kill Switch engaged: {reason}",
        }

    async def reset_kill_switch(self, *, actor: str = "operator") -> dict[str, Any]:
        now = datetime.now(UTC)
        async with self._lock, self.session_factory() as session:
            cfg = await self._ensure_config_locked(session)
            cfg.kill_switch_engaged = False
            cfg.trading_halted = False
            audit = await append_risk_audit(
                session,
                event_type="KILL_SWITCH_RESET",
                actor=actor,
                details="Operator re-armed live/paper risk execution.",
                created_at=now,
            )
            await session.commit()
            await session.refresh(audit)

        return {
            "halted": False,
            "audit_log_id": audit.id,
            "timestamp": now.isoformat(),
            "message": "Risk Manager re-armed.",
        }

    async def list_audit_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        async with self._lock, self.session_factory() as session:
            rows = (
                await session.scalars(
                    select(RiskAuditLog).order_by(RiskAuditLog.id.desc()).limit(limit)
                )
            ).all()
            return [
                {
                    "id": row.id,
                    "event_type": row.event_type,
                    "actor": row.actor,
                    "broker_id": row.broker_id,
                    "details": row.details,
                    "cancelled_orders": row.cancelled_orders,
                    "flattened_positions": row.flattened_positions,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ]

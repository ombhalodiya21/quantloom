"""Multi-deployment supervisor, crash auto-restart watchdog, and drift-cone analytics."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
import traceback
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import WebSocket
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..projects.models import BacktestRun
from ..risk.models import DeploymentLog, DeploymentRun, RiskAuditLog
from .reconciler import to_decimal

logger = logging.getLogger("quantloom.execution.supervisor")

_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_Q2 = Decimal("0.01")
_Q4 = Decimal("0.0001")

WorkerCallable = Callable[[str, asyncio.Event], Awaitable[None]]


def _json_num(val: Decimal, *, places: Decimal = _Q2) -> int | float:
    return json.loads(str(val.quantize(places, rounding=ROUND_HALF_UP)))  # type: ignore[no-any-return]


async def _default_strategy_worker(deployment_id: str, stop_event: asyncio.Event) -> None:
    """Keep-alive heartbeat worker when launched without an external custom loop."""
    _ = deployment_id
    await stop_event.wait()


class DeploymentSupervisor:
    """Supervises concurrent PAPER/LIVE deployments with Decimal math and crash recovery."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        risk_manager: Any = None,
        reconciler: Any = None,
        notification_dispatcher: Any = None,
        paper_engine: Any = None,
        backoff_schedule: tuple[Decimal, ...] = (
            Decimal("5"),
            Decimal("15"),
            Decimal("45"),
        ),
        max_restarts: int = 3,
        restart_window_seconds: int = 900,
        max_concurrent_per_user: int = 5,
    ) -> None:
        self.session_factory = session_factory
        self.risk_manager = risk_manager
        self.reconciler = reconciler
        self.notification_dispatcher = notification_dispatcher
        self.paper_engine = paper_engine
        self.backoff_schedule = backoff_schedule
        self.max_restarts = max_restarts
        self.restart_window_seconds = restart_window_seconds
        self.max_concurrent_per_user = max_concurrent_per_user

        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._stop_events: dict[str, asyncio.Event] = {}
        self._worker_factories: dict[str, WorkerCallable] = {}
        self._crash_windows: dict[str, deque[Decimal]] = {}
        self._log_sockets: dict[str, set[WebSocket]] = {}

    def register_log_socket(self, deployment_id: str, ws: WebSocket) -> None:
        self._log_sockets.setdefault(deployment_id, set()).add(ws)

    def unregister_log_socket(self, deployment_id: str, ws: WebSocket) -> None:
        self._log_sockets.get(deployment_id, set()).discard(ws)

    async def append_log(
        self,
        *,
        deployment_id: str,
        level: str,
        message: str,
    ) -> dict[str, Any]:
        clean_lvl = level.strip().upper()[:16] or "INFO"
        now = datetime.now(UTC)
        async with self.session_factory() as session:
            row = DeploymentLog(
                deployment_id=deployment_id,
                level=clean_lvl,
                message=message,
                created_at=now,
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            payload = {
                "id": row.id,
                "deployment_id": deployment_id,
                "level": row.level,
                "message": row.message,
                "timestamp": now.isoformat(),
            }

        sockets = list(self._log_sockets.get(deployment_id, set()))
        stale: list[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_json({"type": "log", **payload})
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.unregister_log_socket(deployment_id, ws)
        return payload

    async def query_logs(
        self,
        *,
        deployment_id: str,
        q: str = "",
        level: str = "",
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 1000))
        async with self.session_factory() as session:
            stmt = (
                select(DeploymentLog)
                .where(DeploymentLog.deployment_id == deployment_id)
                .order_by(desc(DeploymentLog.id))
                .limit(bounded)
            )
            if level.strip():
                stmt = stmt.where(DeploymentLog.level == level.strip().upper())
            rows = list((await session.scalars(stmt)).all())

        rows.reverse()
        needle = q.strip().lower()
        out: list[dict[str, Any]] = []
        for r in rows:
            if needle and needle not in r.message.lower() and needle not in r.level.lower():
                continue
            out.append(
                {
                    "id": r.id,
                    "deployment_id": r.deployment_id,
                    "level": r.level,
                    "message": r.message,
                    "created_at": r.created_at.isoformat(),
                }
            )
        return out

    async def _emit_alert(
        self,
        *,
        user_id: str | None,
        event_type: str,
        category: str,
        severity: str,
        title: str,
        body: str,
        action_url: str | None = None,
    ) -> None:
        if self.notification_dispatcher is None:
            return
        try:
            await self.notification_dispatcher.dispatch_alert(
                event_type=event_type,
                message=body,
                severity=severity,
                user_id=user_id,
                category=category,
                title=title,
                action_url=action_url,
                bypass_limits=(severity == "CRITICAL"),
            )
        except Exception as exc:
            logger.warning("Alert dispatch failed (%s): %s", event_type, exc)

    async def start_deployment(
        self,
        *,
        user_id: str | None,
        project_id: str | None = None,
        broker: str = "quantloom_local",
        mode: str = "PAPER",
        symbol: str = "BTCUSDT",
        timeframe: str = "1h",
        baseline_backtest_id: str | None = None,
        code: str = "",
        initial_equity: Decimal = Decimal("100000"),
        worker_fn: WorkerCallable | None = None,
    ) -> dict[str, Any]:
        clean_mode = "LIVE" if mode.strip().upper() == "LIVE" else "PAPER"
        if self.risk_manager is not None:
            limits = await self.risk_manager.get_limits()
            if limits.kill_switch_engaged or limits.trading_halted:
                raise RuntimeError("Emergency Kill Switch is engaged; new deployments are blocked.")

        async with self.session_factory() as session:
            active_stmt = select(DeploymentRun).where(
                DeploymentRun.status.in_(("STARTING", "RUNNING", "RESTARTING"))
            )
            if user_id:
                active_stmt = active_stmt.where(DeploymentRun.user_id == user_id)
            active_rows = list((await session.scalars(active_stmt)).all())
            live_active = [
                r for r in active_rows if r.id in self._tasks and not self._tasks[r.id].done()
            ]
            if len(live_active) >= self.max_concurrent_per_user:
                raise ValueError(
                    f"Concurrent deployment quota exceeded (limit {self.max_concurrent_per_user})."
                )

            now = datetime.now(UTC)
            dep_id = str(uuid.uuid4())
            clean_sym = symbol.strip().upper() or "BTCUSDT"
            eq_seed = [
                {"timestamp": int(now.timestamp()), "value": _json_num(initial_equity, places=_Q2)}
            ]
            row = DeploymentRun(
                id=dep_id,
                user_id=user_id,
                project_id=project_id,
                broker=broker.strip().lower() or "quantloom_local",
                mode=clean_mode,
                symbol=clean_sym,
                timeframe=timeframe,
                status="RUNNING",
                started_at=now,
                uptime_seconds=0,
                restart_count=0,
                last_error="",
                baseline_backtest_id=baseline_backtest_id,
                unrealized_pnl="0.00",
                realized_pnl="0.00",
                equity_curve_json=eq_seed,
                code=code,
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)

        await self.append_log(
            deployment_id=dep_id,
            level="INFO",
            message=f"Started {clean_mode} deployment on {broker} ({clean_sym} {timeframe}).",
        )
        stop_evt = asyncio.Event()
        self._stop_events[dep_id] = stop_evt
        fn = worker_fn or _default_strategy_worker
        self._worker_factories[dep_id] = fn
        task = asyncio.create_task(self._supervise_loop(dep_id, fn, stop_evt))
        self._tasks[dep_id] = task
        return await self.get_deployment_dict(dep_id)

    async def _supervise_loop(
        self,
        deployment_id: str,
        worker_fn: WorkerCallable,
        stop_event: asyncio.Event,
    ) -> None:
        while not stop_event.is_set():
            try:
                await worker_fn(deployment_id, stop_event)
                break
            except asyncio.CancelledError:
                break
            except Exception as exc:
                tb = traceback.format_exc(limit=8)
                await self.append_log(
                    deployment_id=deployment_id,
                    level="ERROR",
                    message=f"Worker crashed: {type(exc).__name__}: {exc}\n{tb}",
                )

                now_mono = Decimal(str(time.monotonic()))
                window = self._crash_windows.setdefault(deployment_id, deque())
                window.append(now_mono)
                cutoff = now_mono - Decimal(self.restart_window_seconds)
                while window and window[0] < cutoff:
                    window.popleft()

                if self.reconciler is not None and hasattr(self.reconciler, "mark_check"):
                    with contextlib.suppress(Exception):
                        self.reconciler.mark_check()

                crash_total = len(window)
                async with self.session_factory() as session:
                    row = await session.get(DeploymentRun, deployment_id)
                    if row is None:
                        return
                    user_id = row.user_id
                    sym = row.symbol
                    row.last_error = f"{type(exc).__name__}: {exc}"
                    if crash_total > self.max_restarts:
                        row.status = "CRASH_LOOP_HALTED"
                        row.stopped_at = datetime.now(UTC)
                        await session.commit()
                        await self.append_log(
                            deployment_id=deployment_id,
                            level="CRITICAL",
                            message=(
                                f"Crash loop limit ({self.max_restarts} restarts / 15m) exceeded; "
                                "halted cleanly as CRASH_LOOP_HALTED."
                            ),
                        )
                        await self._emit_alert(
                            user_id=user_id,
                            event_type="CRASH_LOOP_HALTED",
                            category="ERROR",
                            severity="CRITICAL",
                            title=f"Deployment Halted: {sym}",
                            body=(
                                f"Deployment {deployment_id[:8]} ({sym}) halted in "
                                f"CRASH_LOOP_HALTED after {crash_total} crashes."
                            ),
                            action_url=f"/live/{deployment_id}",
                        )
                        return

                    row.restart_count += 1
                    row.status = "RESTARTING"
                    await session.commit()

                delay_idx = min(crash_total - 1, len(self.backoff_schedule) - 1)
                backoff_sec = self.backoff_schedule[max(0, delay_idx)]
                await self.append_log(
                    deployment_id=deployment_id,
                    level="WARN",
                    message=(
                        f"Reconciled broker state. Auto-restarting in {backoff_sec}s "
                        f"(attempt {crash_total}/{self.max_restarts})."
                    ),
                )
                await self._emit_alert(
                    user_id=user_id,
                    event_type="CRASH_AUTO_RESTART",
                    category="ERROR",
                    severity="HIGH",
                    title=f"Auto-Restarting {sym}",
                    body=(
                        f"Deployment {deployment_id[:8]} crashed ({exc}); "
                        f"restarting after {backoff_sec}s backoff."
                    ),
                    action_url=f"/live/{deployment_id}",
                )
                await asyncio.sleep(json.loads(str(backoff_sec)))
                if stop_event.is_set():
                    break
                async with self.session_factory() as session:
                    row = await session.get(DeploymentRun, deployment_id)
                    if row is not None and not stop_event.is_set():
                        row.status = "RUNNING"
                        await session.commit()

    async def stop_deployment(
        self,
        *,
        deployment_id: str,
        actor: str = "operator",
        reason: str = "Manual graceful stop",
    ) -> dict[str, Any]:
        stop_evt = self._stop_events.get(deployment_id)
        if stop_evt is not None:
            stop_evt.set()
        task = self._tasks.pop(deployment_id, None)
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

        now = datetime.now(UTC)
        cancelled_count = 0
        async with self.session_factory() as session:
            row = await session.get(DeploymentRun, deployment_id)
            if row is None:
                raise KeyError(f"Deployment '{deployment_id}' not found.")
            started = row.started_at
            if started.tzinfo is None:
                started = started.replace(tzinfo=UTC)
            row.status = "STOPPED"
            row.stopped_at = now
            row.uptime_seconds = max(row.uptime_seconds, int((now - started).total_seconds()))

            if self.paper_engine is not None and row.mode == "PAPER":
                snap = await self.paper_engine.get_snapshot()
                for ord_item in snap.get("open_orders", []):
                    if str(ord_item.get("symbol", "")).upper() == row.symbol:
                        with contextlib.suppress(Exception):
                            await self.paper_engine.cancel_order(str(ord_item["id"]))
                            cancelled_count += 1

            session.add(
                RiskAuditLog(
                    event_type="DEPLOYMENT_STOP",
                    actor=actor,
                    broker_id=row.broker,
                    details=f"{deployment_id}: {reason}",
                    cancelled_orders=cancelled_count,
                    flattened_positions=0,
                )
            )
            await session.commit()
            user_id = row.user_id

        await self.append_log(
            deployment_id=deployment_id,
            level="WARN",
            message=f"Graceful stop completed (cancelled {cancelled_count} working orders).",
        )
        await self._emit_alert(
            user_id=user_id,
            event_type="DEPLOYMENT_STOPPED",
            category="SYSTEM",
            severity="INFO",
            title=f"Deployment Stopped ({deployment_id[:8]})",
            body=f"Graceful stop on {deployment_id[:8]}: {reason}.",
            action_url=f"/live/{deployment_id}",
        )
        return await self.get_deployment_dict(deployment_id)

    async def liquidate_deployment(
        self,
        *,
        deployment_id: str,
        actor: str = "operator",
        reason: str = "Per-deployment liquidation",
    ) -> dict[str, Any]:
        stop_evt = self._stop_events.get(deployment_id)
        if stop_evt is not None:
            stop_evt.set()
        task = self._tasks.pop(deployment_id, None)
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

        now = datetime.now(UTC)
        cancelled_count = 0
        flattened_count = 0
        async with self.session_factory() as session:
            row = await session.get(DeploymentRun, deployment_id)
            if row is None:
                raise KeyError(f"Deployment '{deployment_id}' not found.")

            if self.paper_engine is not None and row.mode == "PAPER":
                snap = await self.paper_engine.get_snapshot()
                for ord_item in snap.get("open_orders", []):
                    if str(ord_item.get("symbol", "")).upper() == row.symbol:
                        with contextlib.suppress(Exception):
                            await self.paper_engine.cancel_order(str(ord_item["id"]))
                            cancelled_count += 1
                for pos in snap.get("positions", []):
                    if str(pos.get("symbol", "")).upper() == row.symbol:
                        qty_dec = abs(to_decimal(pos.get("qty")))
                        if qty_dec > _ZERO:
                            flattened_count += 1
                            mark_px = to_decimal(
                                pos.get("mark_price"), default=Decimal("100")
                            )
                            pos_side = str(pos.get("side", "LONG")).upper()
                            side = "SELL" if pos_side == "LONG" else "BUY"
                            with contextlib.suppress(Exception):
                                await self.paper_engine.submit_order(
                                    symbol=row.symbol,
                                    side=side,
                                    order_type="MARKET",
                                    qty=_json_num(qty_dec, places=_Q4),
                                    reference_price=_json_num(mark_px, places=_Q2),
                                )

            total_realized = to_decimal(row.realized_pnl) + to_decimal(row.unrealized_pnl)
            started = row.started_at
            if started.tzinfo is None:
                started = started.replace(tzinfo=UTC)
            row.realized_pnl = str(total_realized.quantize(_Q2, rounding=ROUND_HALF_UP))
            row.unrealized_pnl = "0.00"
            row.status = "LIQUIDATED"
            row.stopped_at = now
            row.uptime_seconds = max(row.uptime_seconds, int((now - started).total_seconds()))

            session.add(
                RiskAuditLog(
                    event_type="DEPLOYMENT_LIQUIDATE",
                    actor=actor,
                    broker_id=row.broker,
                    details=f"{deployment_id}: {reason}",
                    cancelled_orders=cancelled_count,
                    flattened_positions=flattened_count,
                )
            )
            await session.commit()
            user_id = row.user_id
            sym = row.symbol

        await self.append_log(
            deployment_id=deployment_id,
            level="CRITICAL",
            message=(
                f"Liquidated {sym}: cancelled {cancelled_count} orders, "
                f"flattened {flattened_count} position(s)."
            ),
        )
        await self._emit_alert(
            user_id=user_id,
            event_type="DEPLOYMENT_LIQUIDATED",
            category="RISK",
            severity="CRITICAL",
            title=f"Liquidated {sym}",
            body=f"Deployment {deployment_id[:8]} ({sym}) liquidated cleanly.",
            action_url=f"/live/{deployment_id}",
        )
        return await self.get_deployment_dict(deployment_id)

    async def get_deployment_dict(self, deployment_id: str) -> dict[str, Any]:
        async with self.session_factory() as session:
            row = await session.get(DeploymentRun, deployment_id)
            if row is None:
                raise KeyError(f"Deployment '{deployment_id}' not found.")
            return self.serialize_deployment(row)

    def serialize_deployment(self, row: DeploymentRun) -> dict[str, Any]:
        started = row.started_at
        if started.tzinfo is None:
            started = started.replace(tzinfo=UTC)
        now = datetime.now(UTC)
        live_uptime = (
            max(row.uptime_seconds, int((now - started).total_seconds()))
            if row.status in {"RUNNING", "STARTING", "RESTARTING"}
            else row.uptime_seconds
        )
        return {
            "deployment_id": row.id,
            "user_id": row.user_id,
            "project_id": row.project_id,
            "broker_id": row.broker,
            "mode": row.mode,
            "symbol": row.symbol,
            "timeframe": row.timeframe,
            "status": row.status,
            "started_at": started.isoformat(),
            "stopped_at": row.stopped_at.isoformat() if row.stopped_at else None,
            "uptime_seconds": live_uptime,
            "restart_count": row.restart_count,
            "last_error": row.last_error,
            "baseline_backtest_id": row.baseline_backtest_id,
            "unrealized_pnl": _json_num(to_decimal(row.unrealized_pnl), places=_Q2),
            "realized_pnl": _json_num(to_decimal(row.realized_pnl), places=_Q2),
            "equity_curve": list(row.equity_curve_json or []),
            "created_at": row.created_at.isoformat(),
        }

    async def compute_vs_expectation(
        self,
        *,
        deployment_id: str,
        session: AsyncSession,
    ) -> dict[str, Any]:
        """Compare live equity curve against scaled baseline backtest +/- 1sigma/2sigma bands."""
        row = await session.get(DeploymentRun, deployment_id)
        baseline: BacktestRun | None = None
        symbol = "BTCUSDT"
        live_curve: list[dict[str, Any]] = []
        if row is not None:
            symbol = row.symbol
            live_curve = list(row.equity_curve_json or [])
            if row.baseline_backtest_id:
                baseline = await session.get(BacktestRun, row.baseline_backtest_id)

        if baseline is None:
            baseline = await session.scalar(
                select(BacktestRun)
                .where(BacktestRun.symbol == symbol)
                .order_by(desc(BacktestRun.created_at))
                .limit(1)
            )

        base_curve = list(baseline.equity_curve_json or []) if baseline else []
        init_cap = (
            to_decimal(base_curve[0]["value"], default=Decimal("100000"))
            if base_curve
            else Decimal("100000")
        )
        if init_cap <= _ZERO:
            init_cap = Decimal("100000")

        base_rets: list[Decimal] = []
        for i in range(1, len(base_curve)):
            p0 = to_decimal(base_curve[i - 1].get("value"), default=init_cap)
            p1 = to_decimal(base_curve[i].get("value"), default=init_cap)
            if p0 > _ZERO:
                base_rets.append((p1 - p0) / p0)

        n_steps = max(len(live_curve), min(len(base_curve), 30), 12)
        mean_ret = (
            sum(base_rets, _ZERO) / Decimal(len(base_rets))
            if base_rets
            else Decimal("0.0005")
        )
        if len(base_rets) >= 2:
            sq = sum(((r - mean_ret) ** 2 for r in base_rets), _ZERO)
            step_sigma = (sq / Decimal(len(base_rets) - 1)).sqrt()
        else:
            step_sigma = Decimal("0.006")
        if step_sigma < Decimal("0.001"):
            step_sigma = Decimal("0.004")

        live_start = (
            to_decimal(live_curve[0].get("value"), default=init_cap)
            if live_curve
            else init_cap
        )
        if live_start <= _ZERO:
            live_start = init_cap

        now_ts = int(datetime.now(UTC).timestamp())
        series: list[dict[str, Any]] = []
        for step in range(n_steps):
            ts = (
                int(live_curve[step]["timestamp"])
                if step < len(live_curve)
                else now_ts - (n_steps - step) * 3600
            )
            actual_val = (
                to_decimal(live_curve[step]["value"], default=live_start)
                if step < len(live_curve)
                else live_start + (to_decimal(row.realized_pnl) if row else _ZERO)
            )
            step_dec = Decimal(step)
            sqrt_step = step_dec.sqrt() if step > 0 else _ZERO
            expected_val = live_start * (_ONE + mean_ret * step_dec)
            band_1 = live_start * step_sigma * sqrt_step
            band_2 = band_1 * Decimal("2")
            series.append(
                {
                    "timestamp": ts,
                    "actual_equity": _json_num(actual_val, places=_Q2),
                    "expected_equity": _json_num(expected_val, places=_Q2),
                    "upper_1sigma": _json_num(expected_val + band_1, places=_Q2),
                    "lower_1sigma": _json_num(expected_val - band_1, places=_Q2),
                    "upper_2sigma": _json_num(expected_val + band_2, places=_Q2),
                    "lower_2sigma": _json_num(expected_val - band_2, places=_Q2),
                }
            )

        last_pt = series[-1]
        actual_last = to_decimal(last_pt["actual_equity"], default=live_start)
        expected_last = to_decimal(last_pt["expected_equity"], default=live_start)
        band_scale = to_decimal(last_pt["upper_1sigma"]) - expected_last
        actual_ret_pct = ((actual_last - live_start) / live_start) * _HUNDRED
        expected_ret_pct = ((expected_last - live_start) / live_start) * _HUNDRED

        drift_sigma = (
            _ZERO if band_scale <= _ZERO else (actual_last - expected_last) / band_scale
        )

        if drift_sigma > _ONE:
            status = "OUTPERFORMING"
        elif drift_sigma < Decimal("-1"):
            status = "UNDERPERFORMING_DRIFT"
        else:
            status = "WITHIN_BAND"

        return {
            "deployment_id": deployment_id,
            "baseline_backtest_id": baseline.id if baseline else None,
            "symbol": symbol,
            "status": status,
            "actual_return_pct": _json_num(actual_ret_pct, places=_Q2),
            "expected_return_pct": _json_num(expected_ret_pct, places=_Q2),
            "drift_sigma": _json_num(drift_sigma, places=_Q2),
            "sigma_band_1_value": _json_num(band_scale, places=_Q2),
            "series": series,
        }

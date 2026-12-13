from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sys
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from fastapi import WebSocket
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..backtest.sandbox import StrategyValidationError, validate_strategy_ast
from ..market_data.hub import MarketDataRegistry
from ..quant.decimal_utils import Q8, dec, json_num
from .engine import PaperOrderError, PaperTradingEngine
from .models import PaperStrategyRun


@dataclass
class ManagedRun:
    run_id: str
    portfolio_id: str
    symbol: str
    timeframe: str
    broker_mode: str
    code: str
    status: str = "RUNNING"
    api_key: str = ""
    api_secret: str = ""
    logs: deque[dict[str, str]] = field(default_factory=lambda: deque(maxlen=250))
    sockets: set[WebSocket] = field(default_factory=set)
    task: asyncio.Task[None] | None = None
    proc: asyncio.subprocess.Process | None = None
    pause_event: asyncio.Event = field(default_factory=asyncio.Event)

    def __post_init__(self) -> None:
        self.pause_event.set()


class PaperStrategyManager:
    """Manages Paper-Live Python strategies as sandboxed async tasks with WS log streaming."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        market_registry: MarketDataRegistry,
        paper_engine: PaperTradingEngine,
    ) -> None:
        self.session_factory = session_factory
        self.market_registry = market_registry
        self.paper_engine = paper_engine
        self._runs: dict[str, ManagedRun] = {}
        self._lock = asyncio.Lock()

    async def deploy_strategy(
        self,
        *,
        code: str,
        symbol: str,
        timeframe: str = "1m",
        broker_mode: str = "quantloom_local",
        portfolio_id: str = "default",
        api_key: str = "",
        api_secret: str = "",
        tick_interval_seconds: float = 2.0,
    ) -> dict[str, object]:
        validate_strategy_ast(code)

        clean_symbol = symbol.strip().upper()
        run_id = f"run-{uuid.uuid4().hex[:10]}"

        async with self.session_factory() as session:
            await self.paper_engine._ensure_portfolio_locked(session, portfolio_id)
            row = PaperStrategyRun(
                id=run_id,
                portfolio_id=portfolio_id,
                symbol=clean_symbol,
                timeframe=timeframe,
                broker_mode=broker_mode,
                code=code,
                status="RUNNING",
            )
            session.add(row)
            await session.commit()

        await self.market_registry.ensure_symbol_tracked(clean_symbol)
        managed = ManagedRun(
            run_id=run_id,
            portfolio_id=portfolio_id,
            symbol=clean_symbol,
            timeframe=timeframe,
            broker_mode=broker_mode,
            code=code,
            status="RUNNING",
            api_key=api_key,
            api_secret=api_secret,
        )
        async with self._lock:
            self._runs[run_id] = managed

        await self._append_log(
            managed,
            "INFO",
            f"Deployed Paper-Live strategy on {clean_symbol} ({timeframe}, {broker_mode}).",
        )
        managed.task = asyncio.create_task(
            self._run_loop(managed, tick_interval_seconds=tick_interval_seconds)
        )
        return self._run_to_dict(managed)

    async def pause_run(self, run_id: str) -> dict[str, object]:
        managed = self._runs.get(run_id)
        if managed is None:
            raise PaperOrderError(f"Strategy run '{run_id}' not found.")
        managed.status = "PAUSED"
        managed.pause_event.clear()
        await self._persist_status(run_id, "PAUSED")
        await self._append_log(managed, "WARN", "Strategy paused by operator.")
        return self._run_to_dict(managed)

    async def resume_run(self, run_id: str) -> dict[str, object]:
        managed = self._runs.get(run_id)
        if managed is None:
            raise PaperOrderError(f"Strategy run '{run_id}' not found.")
        if managed.status == "STOPPED":
            raise PaperOrderError("Stopped strategies cannot be resumed; deploy a new run.")
        managed.status = "RUNNING"
        managed.pause_event.set()
        await self._persist_status(run_id, "RUNNING")
        await self._append_log(managed, "INFO", "Strategy resumed by operator.")
        return self._run_to_dict(managed)

    async def stop_run(self, run_id: str) -> dict[str, object]:
        managed = self._runs.get(run_id)
        if managed is None:
            raise PaperOrderError(f"Strategy run '{run_id}' not found.")
        managed.status = "STOPPED"
        managed.pause_event.set()
        if managed.proc is not None and managed.proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                managed.proc.terminate()
        if managed.task is not None and not managed.task.done():
            managed.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await managed.task
        await self._persist_status(run_id, "STOPPED")
        await self._append_log(managed, "WARN", "Strategy stopped and sandbox terminated.")
        return self._run_to_dict(managed)

    async def stop_all(self) -> None:
        for run_id in list(self._runs.keys()):
            managed = self._runs.get(run_id)
            if managed and managed.status in {"RUNNING", "PAUSED", "PAUSED_DRIFT"}:
                await self.stop_run(run_id)

    async def pause_all_for_drift(self, status_label: str = "PAUSED_DRIFT") -> list[str]:
        paused: list[str] = []
        for run_id, managed in list(self._runs.items()):
            if managed.status == "RUNNING":
                managed.pause_event.clear()
                managed.status = status_label
                await self._persist_status(run_id, status_label)
                await self._append_log(
                    managed,
                    "WARN",
                    "RECONCILIATION_DRIFT detected: auto-paused strategy execution.",
                )
                paused.append(run_id)
        return paused

    async def list_runs(self, portfolio_id: str = "default") -> list[dict[str, object]]:
        if self._runs:
            return [
                self._run_to_dict(run)
                for run in sorted(self._runs.values(), key=lambda r: r.run_id, reverse=True)
                if run.portfolio_id == portfolio_id
            ]
        async with self.session_factory() as session:
            rows = (
                await session.scalars(
                    select(PaperStrategyRun)
                    .where(PaperStrategyRun.portfolio_id == portfolio_id)
                    .order_by(PaperStrategyRun.created_at.desc())
                    .limit(20)
                )
            ).all()
        return [
            {
                "run_id": row.id,
                "portfolio_id": row.portfolio_id,
                "symbol": row.symbol,
                "timeframe": row.timeframe,
                "broker_mode": row.broker_mode,
                "status": row.status,
                "logs": [],
            }
            for row in rows
        ]

    async def attach_log_socket(self, run_id: str, ws: WebSocket) -> bool:
        managed = self._runs.get(run_id)
        if managed is None:
            return False
        managed.sockets.add(ws)
        for item in list(managed.logs):
            try:
                await ws.send_json(item)
            except Exception:
                managed.sockets.discard(ws)
                return True
        return True

    def detach_log_socket(self, run_id: str, ws: WebSocket) -> None:
        managed = self._runs.get(run_id)
        if managed is not None:
            managed.sockets.discard(ws)

    async def _run_loop(self, managed: ManagedRun, *, tick_interval_seconds: float) -> None:
        backend_root = Path(__file__).resolve().parents[2]
        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
        }
        try:
            _prov, seed_bars, _status, _fb = await self.market_registry.get_candles(
                managed.symbol,
                timeframe=managed.timeframe,
                limit=40,
            )
            snapshot = await self.paper_engine.get_snapshot(portfolio_id=managed.portfolio_id)
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "app.paper.live_worker",
                cwd=str(backend_root),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=safe_env,
            )
            managed.proc = proc
            assert proc.stdin is not None and proc.stdout is not None

            init_payload = json.dumps(
                {
                    "code": managed.code,
                    "symbol": managed.symbol,
                    "timeframe": managed.timeframe,
                    "initial_cash": snapshot["cash_balance"],
                    "seed_bars": [b.model_dump() for b in seed_bars],
                }
            )
            proc.stdin.write((init_payload + "\n").encode("utf-8"))
            await proc.stdin.drain()

            ready_line = await asyncio.wait_for(proc.stdout.readline(), timeout=10.0)
            if not ready_line:
                raise StrategyValidationError("Paper-Live worker terminated during startup.")
            ready_data = json.loads(ready_line.decode("utf-8"))
            if ready_data.get("error"):
                raise StrategyValidationError(str(ready_data["error"]))
            for line in ready_data.get("logs", []):
                await self._append_log(managed, "INFO", str(line))

            stale_logged = False
            while managed.status in {"RUNNING", "PAUSED"}:
                await managed.pause_event.wait()
                if managed.status not in {"RUNNING", "PAUSED"}:
                    break

                stale, age_s, thresh_s = self.market_registry.is_feed_stale(managed.symbol)
                if stale:
                    if not stale_logged:
                        await self._append_log(
                            managed,
                            "FEED_STALE",
                            f"Feed for {managed.symbol} stale ({age_s:.1f}s > {thresh_s:.1f}s). "
                            "Blocking signals until recovery.",
                        )
                        stale_logged = True
                    await asyncio.sleep(tick_interval_seconds)
                    continue
                if stale_logged:
                    stale_logged = False
                    await self._append_log(
                        managed,
                        "INFO",
                        f"FEED_RECOVERED for {managed.symbol}. Resuming signal evaluation.",
                    )

                tick = await self.market_registry._poll_or_simulate_symbol(managed.symbol)
                snap = await self.paper_engine.get_snapshot(portfolio_id=managed.portfolio_id)
                raw_positions = snap.get("positions")
                pos_list = raw_positions if isinstance(raw_positions, list) else []
                pos_map = {
                    str(p["symbol"]): json_num(
                        dec(p["qty"]) if p["side"] == "LONG" else -dec(p["qty"]), places=Q8
                    )
                    for p in pos_list
                    if isinstance(p, dict)
                }
                step_payload = json.dumps(
                    {
                        "bar": {
                            "timestamp": tick.timestamp,
                            "open": tick.price,
                            "high": tick.ask or tick.price,
                            "low": tick.bid or tick.price,
                            "close": tick.price,
                            "volume": 100.0,
                        },
                        "cash": snap["cash_balance"],
                        "positions": pos_map,
                    }
                )
                proc.stdin.write((step_payload + "\n").encode("utf-8"))
                await proc.stdin.drain()

                out_line = await asyncio.wait_for(proc.stdout.readline(), timeout=8.0)
                if not out_line:
                    break
                out_data = json.loads(out_line.decode("utf-8"))
                if out_data.get("error"):
                    await self._append_log(managed, "WARN", str(out_data["error"]))
                    managed.status = "ERROR"
                    await self._persist_status(managed.run_id, "ERROR")
                    break

                for line in out_data.get("logs", []):
                    await self._append_log(managed, "INFO", str(line))

                for raw_order in out_data.get("orders", []):
                    try:
                        order_res = await self.paper_engine.submit_order(
                            symbol=str(raw_order["symbol"]),
                            side=str(raw_order["side"]),
                            order_type=str(raw_order.get("order_type", "MARKET")),
                            qty=json_num(dec(raw_order["qty"]), places=Q8),
                            limit_price=raw_order.get("limit_price"),
                            broker_mode=managed.broker_mode,
                            portfolio_id=managed.portfolio_id,
                            api_key=managed.api_key,
                            api_secret=managed.api_secret,
                        )
                        await self._append_log(
                            managed,
                            "SIGNAL",
                            f"Order {order_res['side']} {order_res['qty']} {order_res['symbol']} "
                            f"[{order_res['status']}] -> {order_res.get('reason', '')}",
                        )
                    except (PaperOrderError, Exception) as exc:
                        await self._append_log(managed, "WARN", f"Order rejected: {exc}")

                await asyncio.sleep(tick_interval_seconds)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            managed.status = "ERROR"
            await self._persist_status(managed.run_id, "ERROR")
            await self._append_log(managed, "WARN", f"Strategy error: {exc}")
        finally:
            if managed.proc is not None and managed.proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    managed.proc.terminate()

    async def _persist_status(self, run_id: str, status: str) -> None:
        async with self.session_factory() as session:
            row = await session.get(PaperStrategyRun, run_id)
            if row is not None:
                row.status = status
                await session.commit()

    async def _append_log(self, managed: ManagedRun, level: str, message: str) -> None:
        entry = {
            "id": uuid.uuid4().hex[:10],
            "run_id": managed.run_id,
            "timestamp": datetime.now(UTC).isoformat(),
            "level": level,
            "message": message,
        }
        managed.logs.append(entry)
        stale: list[WebSocket] = []
        for ws in list(managed.sockets):
            try:
                await ws.send_json(entry)
            except Exception:
                stale.append(ws)
        for ws in stale:
            managed.sockets.discard(ws)

    @staticmethod
    def _run_to_dict(run: ManagedRun) -> dict[str, object]:
        return {
            "run_id": run.run_id,
            "portfolio_id": run.portfolio_id,
            "symbol": run.symbol,
            "timeframe": run.timeframe,
            "broker_mode": run.broker_mode,
            "status": run.status,
            "logs": list(run.logs)[-30:],
        }

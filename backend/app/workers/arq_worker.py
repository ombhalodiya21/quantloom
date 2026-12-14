"""Distributed ARQ/Valkey optimization and backtest job queue with local fallback."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

from arq import create_pool
from arq.connections import RedisSettings
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.schemas import OHLCVBar

_LOGGER = logging.getLogger("quantloom.workers.arq")
QUEUE_NAME = "quantloom:jobs"


def get_valkey_dsn() -> str | None:
    """Return configured Valkey/Redis DSN when distributed worker queueing is enabled."""
    raw = os.getenv("VALKEY_URL") or os.getenv("REDIS_URL") or ""
    cleaned = raw.strip()
    return cleaned or None


def _redact_dsn(dsn: str | None) -> str | None:
    if not dsn:
        return None
    parsed = urlparse(dsn)
    host = parsed.hostname or "localhost"
    port = f":{parsed.port}" if parsed.port else ""
    path = parsed.path or "/0"
    scheme = parsed.scheme or "redis"
    return f"{scheme}://{host}{port}{path}"


def get_queue_backend_status() -> dict[str, Any]:
    """Return runtime queue dispatch status without exposing credentials."""
    dsn = get_valkey_dsn()
    return {
        "backend": "arq_valkey" if dsn else "asyncio_local",
        "configured": bool(dsn),
        "queue_name": QUEUE_NAME,
        "endpoint": _redact_dsn(dsn),
    }


def _serialize_bars(bars: list[OHLCVBar]) -> list[dict[str, Any]]:
    return [b.model_dump() for b in bars]


def _deserialize_bars(raw_bars: list[dict[str, Any]]) -> list[OHLCVBar]:
    return [OHLCVBar.model_validate(item) for item in raw_bars]


async def arq_run_backtest_job(ctx: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """Execute a sandboxed backtest task inside an ARQ worker process."""
    from app.backtest.sandbox import run_sandboxed_backtest

    bars = _deserialize_bars(list(payload.get("bars") or []))
    res = await asyncio.to_thread(
        run_sandboxed_backtest,
        code=str(payload["code"]),
        bars=bars,
        symbol=str(payload["symbol"]),
        timeframe=str(payload.get("timeframe", "1h")),
        initial_capital=float(payload.get("initial_capital", 100_000.0)),
        slippage_bps=float(payload.get("slippage_bps", 5.0)),
        commission_model=str(payload.get("commission_model", "binance_spot")),
        commission_pct=float(payload.get("commission_pct", 0.1)),
        base_currency=payload.get("base_currency"),
        margin_mode=str(payload.get("margin_mode", "CASH")),
        india_segment=payload.get("india_segment"),
    )
    return {
        "symbol": str(payload["symbol"]),
        "metrics": res.metrics.model_dump(),
        "equity_points": len(res.equity_curve),
        "trades": len(res.trades),
    }


async def _resolve_worker_session_factory(
    ctx: dict[str, Any],
) -> tuple[async_sessionmaker[AsyncSession], Any | None]:
    existing = ctx.get("session_factory")
    if existing is not None:
        return existing, None
    from app.config import settings
    from app.paper.models import (
        create_paper_engine,
        create_paper_session_factory,
        init_paper_db,
    )

    engine = create_paper_engine(settings.resolved_database_url)
    await init_paper_db(engine)
    return create_paper_session_factory(engine), engine


async def arq_run_optimization_job(ctx: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """Execute optimization job payload inside an ARQ worker process."""
    from app.quant.optimizer import (
        ParamRangeSpec,
        execute_genetic_optimization_job,
        execute_optimization_job,
        execute_wfm_optimization_job,
    )

    session_factory, owned_engine = await _resolve_worker_session_factory(ctx)
    try:
        job_id = str(payload["job_id"])
        mode = str(payload.get("mode", "GRID")).upper()
        bars = _deserialize_bars(list(payload.get("bars") or []))
        max_conc = int(payload.get("max_concurrency", 4))

        if mode == "GENETIC":
            specs = [ParamRangeSpec.model_validate(s) for s in (payload.get("param_space") or [])]
            ga = dict(payload.get("ga_options") or {})
            await execute_genetic_optimization_job(
                job_id=job_id,
                bars=bars,
                param_space=specs,
                session_factory=session_factory,
                population_size=int(ga.get("population_size", 8)),
                generations=int(ga.get("generations", 3)),
                crossover_rate=Decimal(str(ga.get("crossover_rate", "0.7"))),
                mutation_rate=Decimal(str(ga.get("mutation_rate", "0.25"))),
                elitism=int(ga.get("elitism", 1)),
                seed=int(ga.get("seed", 42)),
                max_concurrency=max_conc,
            )
        elif mode == "WFM":
            wfm = dict(payload.get("wfm_options") or {})
            trial_sets = list(payload.get("trial_sets") or [])
            await execute_wfm_optimization_job(
                job_id=job_id,
                bars=bars,
                trial_param_sets=trial_sets,
                session_factory=session_factory,
                window_counts=tuple(int(w) for w in (wfm.get("window_counts") or [3, 4, 5])),
                oos_ratios=tuple(
                    Decimal(str(r)) for r in (wfm.get("oos_ratios") or ["0.20", "0.25", "0.33"])
                ),
                max_concurrency=max_conc,
            )
        else:
            trial_sets = list(payload.get("trial_sets") or [])
            await execute_optimization_job(
                job_id=job_id,
                bars=bars,
                trial_param_sets=trial_sets,
                session_factory=session_factory,
                max_concurrency=max_conc,
            )
        return {"job_id": job_id, "mode": mode, "status": "DISPATCHED_COMPLETE"}
    finally:
        if owned_engine is not None:
            await owned_engine.dispose()


async def enqueue_optimization_job(
    *,
    job_id: str,
    mode: str,
    bars: list[OHLCVBar],
    param_space: list[Any],
    trial_sets: list[dict[str, int | float]],
    session_factory: async_sessionmaker[AsyncSession],
    ga_options: dict[str, Any] | None = None,
    wfm_options: dict[str, Any] | None = None,
    max_concurrency: int = 4,
    task_registry: dict[str, asyncio.Task[None]] | None = None,
    pool_factory: Callable[[RedisSettings], Awaitable[Any]] | None = None,
) -> str:
    """Enqueue optimization work via ARQ/Valkey if configured, else run locally via asyncio."""
    dsn = get_valkey_dsn()
    if dsn or pool_factory is not None:
        settings = RedisSettings.from_dsn(dsn or "redis://127.0.0.1:6379/0")
        factory = pool_factory or create_pool
        pool = None
        try:
            pool = await factory(settings)
            payload = {
                "job_id": job_id,
                "mode": mode,
                "bars": _serialize_bars(bars),
                "param_space": [
                    s.model_dump(mode="json") if hasattr(s, "model_dump") else dict(s)
                    for s in param_space
                ],
                "trial_sets": trial_sets,
                "ga_options": ga_options or {},
                "wfm_options": wfm_options or {},
                "max_concurrency": max_concurrency,
            }
            await pool.enqueue_job("arq_run_optimization_job", payload, _queue_name=QUEUE_NAME)
            return "arq_valkey"
        except Exception as exc:
            _LOGGER.warning(
                "ARQ/Valkey dispatch failed (%s); falling back to local asyncio runner for job %s.",
                type(exc).__name__,
                job_id,
            )
        finally:
            if pool is not None:
                aclose = getattr(pool, "aclose", None) or getattr(pool, "close", None)
                if callable(aclose):
                    res = aclose()
                    if asyncio.iscoroutine(res):
                        await res

    from app.quant.optimizer import (
        execute_genetic_optimization_job,
        execute_optimization_job,
        execute_wfm_optimization_job,
    )

    if mode == "GENETIC":
        ga = ga_options or {}
        coro = execute_genetic_optimization_job(
            job_id=job_id,
            bars=bars,
            param_space=param_space,
            session_factory=session_factory,
            population_size=int(ga.get("population_size", 8)),
            generations=int(ga.get("generations", 3)),
            crossover_rate=Decimal(str(ga.get("crossover_rate", "0.7"))),
            mutation_rate=Decimal(str(ga.get("mutation_rate", "0.25"))),
            elitism=int(ga.get("elitism", 1)),
            seed=int(ga.get("seed", 42)),
            max_concurrency=max_concurrency,
        )
    elif mode == "WFM":
        wfm = wfm_options or {}
        coro = execute_wfm_optimization_job(
            job_id=job_id,
            bars=bars,
            trial_param_sets=trial_sets,
            session_factory=session_factory,
            window_counts=tuple(int(w) for w in (wfm.get("window_counts") or [3, 4, 5])),
            oos_ratios=tuple(
                Decimal(str(r)) for r in (wfm.get("oos_ratios") or ["0.20", "0.25", "0.33"])
            ),
            max_concurrency=max_concurrency,
        )
    else:
        coro = execute_optimization_job(
            job_id=job_id,
            bars=bars,
            trial_param_sets=trial_sets,
            session_factory=session_factory,
            max_concurrency=max_concurrency,
        )

    task = asyncio.create_task(coro)
    if task_registry is not None:
        task_registry[job_id] = task

        def _cleanup_task(_t: asyncio.Task[None], jid: str = job_id) -> None:
            task_registry.pop(jid, None)

        task.add_done_callback(_cleanup_task)
    return "asyncio_local"


class WorkerSettings:
    """ARQ worker configuration executed via `arq app.workers.arq_worker.WorkerSettings`."""

    functions = [arq_run_optimization_job, arq_run_backtest_job]
    queue_name = QUEUE_NAME
    max_jobs = 8
    job_timeout = 600
    redis_settings = RedisSettings.from_dsn(get_valkey_dsn() or "redis://127.0.0.1:6379/0")

"""Sandboxed concurrent Grid/Random parameter optimizer with Decimal precision & WS progress."""

from __future__ import annotations

import ast
import asyncio
import contextlib
import itertools
import json
import logging
import random
import re
import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..accounts.router import db_session
from ..backtest import (
    StrategyTimeoutError,
    StrategyValidationError,
    run_sandboxed_backtest,
    validate_strategy_ast,
)
from ..market_data.base import OHLCVBar
from ..projects.models import OptimizationJob, OptimizationTrial
from ..projects.router import require_project_role
from ..security import require_api_auth, verify_websocket_security

logger = logging.getLogger("quantloom.quant.optimizer")
router = APIRouter(tags=["optimizer"])
DbSession = Annotated[AsyncSession, Depends(db_session)]

_ZERO = Decimal("0")
_Q4 = Decimal("0.0001")
_VALID_PARAM_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_JOB_CANCEL_EVENTS: dict[str, asyncio.Event] = {}
_JOB_TASKS: dict[str, asyncio.Task[None]] = {}
_JOB_SOCKETS: dict[str, set[WebSocket]] = {}


def _dec(value: Any, *, default: Decimal = _ZERO) -> Decimal:
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return default


def _json_num(value: Decimal, *, places: Decimal = _Q4) -> int | float:
    return json.loads(str(value.quantize(places, rounding=ROUND_HALF_UP)))  # type: ignore[no-any-return]


class ParamRangeSpec(BaseModel):
    name: str = Field(min_length=1, max_length=48)
    min_val: Decimal
    max_val: Decimal
    step: Decimal = Field(gt=_ZERO)
    param_type: Literal["int", "decimal"] = "int"

    @field_validator("name")
    @classmethod
    def validate_ident(cls, value: str) -> str:
        clean = value.strip()
        if not _VALID_PARAM_RE.match(clean):
            raise ValueError(f"Invalid Python parameter identifier '{value}'.")
        if clean.startswith("_") or clean in {"Strategy", "StrategyContext", "BarEvent"}:
            raise ValueError(f"Parameter name '{clean}' is reserved.")
        return clean


class OptimizationCreateRequest(BaseModel):
    project_id: str | None = None
    symbol: str = Field(default="BTCUSDT", min_length=1, max_length=32)
    timeframe: str = Field(default="1h", pattern="^(1m|5m|15m|1h|1d)$")
    provider: str = Field(default="auto", pattern="^(auto|binance|alpaca|finnhub|kotak_neo)$")
    start_date: str | None = None
    end_date: str | None = None
    mode: Literal["GRID", "RANDOM"] = "GRID"
    objective: Literal["sharpe", "calmar", "total_return", "profit_factor"] = "sharpe"
    param_space: list[ParamRangeSpec] = Field(min_length=1, max_length=5)
    max_trials: int = Field(default=36, ge=1, le=100)
    max_concurrency: int = Field(default=4, ge=1, le=6)
    seed: int = Field(default=42, ge=0, le=999_999)
    initial_capital: Decimal = Field(default=Decimal("100000"), gt=_ZERO, le=Decimal("100000000"))
    slippage_bps: Decimal = Field(default=Decimal("5"), ge=_ZERO, le=Decimal("500"))
    commission_model: Literal[
        "binance_spot", "binance_perp", "kotak_neo_equity", "kotak_neo_fno", "custom"
    ] = "binance_spot"
    commission_pct: Decimal = Field(default=Decimal("0.1"), ge=_ZERO, le=Decimal("5"))
    india_segment: Literal["NSE_EQ_CNC", "NSE_EQ_MIS", "NFO_FUT", "NFO_OPT"] | None = None
    limit: int = Field(default=120, ge=20, le=500)
    code: str = Field(min_length=10, max_length=50_000)


def expand_param_values(spec: ParamRangeSpec) -> list[int | float]:
    """Generate exact Decimal-stepped scalar parameter values without float drift."""
    if spec.max_val < spec.min_val:
        raise ValueError(f"Parameter '{spec.name}': max_val must be >= min_val.")
    values: list[int | float] = []
    cur = spec.min_val
    guard = 0
    while cur <= spec.max_val and guard < 60:
        if spec.param_type == "int":
            values.append(int(cur.to_integral_value(rounding=ROUND_HALF_UP)))
        else:
            values.append(_json_num(cur))
        cur += spec.step
        guard += 1
    return list(dict.fromkeys(values))


def build_trial_param_sets(
    *,
    param_space: list[ParamRangeSpec],
    mode: Literal["GRID", "RANDOM"],
    max_trials: int = 36,
    seed: int = 42,
) -> tuple[list[dict[str, int | float]], int]:
    """Build deterministic GRID or seeded RANDOM trial parameter combinations."""
    axes = [expand_param_values(spec) for spec in param_space]
    names = [spec.name for spec in param_space]
    total_combos = 1
    for axis in axes:
        total_combos *= max(1, len(axis))

    if mode == "GRID":
        if total_combos > 200:
            raise ValueError(
                f"Grid space expands to {total_combos} trials (limit 200). "
                "Increase step sizes or switch to RANDOM mode."
            )
        trials = [
            dict(zip(names, combo, strict=True))
            for combo in itertools.islice(itertools.product(*axes), max_trials)
        ]
        return trials, total_combos

    rng = random.Random(seed)
    target = min(max_trials, total_combos)
    seen: set[tuple[int | float, ...]] = set()
    sampled: list[dict[str, int | float]] = []
    attempts = 0
    while len(sampled) < target and attempts < target * 12:
        attempts += 1
        pick = tuple(rng.choice(axis) for axis in axes)
        if pick in seen:
            continue
        seen.add(pick)
        sampled.append(dict(zip(names, pick, strict=True)))
    return sampled, total_combos


def inject_strategy_params(code: str, params: dict[str, int | float]) -> str:
    """Safely inject numeric optimization parameters into an AST-validated strategy."""
    tree = validate_strategy_ast(code)
    for key, val in params.items():
        if not _VALID_PARAM_RE.match(key):
            raise StrategyValidationError(f"Invalid parameter identifier '{key}'.")
        if not isinstance(val, (int, float)) or isinstance(val, bool):
            raise StrategyValidationError(f"Invalid parameter value type for '{key}'.")

    updated_top_names: set[str] = set()
    new_body: list[ast.stmt] = []
    has_params_dict = False

    for stmt in tree.body:
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
        ):
            target_id = stmt.targets[0].id
            if target_id == "PARAMS":
                has_params_dict = True
                stmt = ast.Assign(
                    targets=[ast.Name(id="PARAMS", ctx=ast.Store())],
                    value=ast.parse(json.dumps(params), mode="eval").body,
                )
            elif target_id in params:
                stmt = ast.Assign(
                    targets=[ast.Name(id=target_id, ctx=ast.Store())],
                    value=ast.Constant(value=params[target_id]),
                )
                updated_top_names.add(target_id)
        new_body.append(stmt)

    prefix: list[ast.stmt] = []
    if not has_params_dict:
        prefix.append(
            ast.Assign(
                targets=[ast.Name(id="PARAMS", ctx=ast.Store())],
                value=ast.parse(json.dumps(params), mode="eval").body,
            )
        )
    for k, v in params.items():
        if k not in updated_top_names:
            prefix.append(
                ast.Assign(
                    targets=[ast.Name(id=k, ctx=ast.Store())],
                    value=ast.Constant(value=v),
                )
            )

    class _SelfParamUpdater(ast.NodeTransformer):
        def visit_Assign(self, node: ast.Assign) -> ast.AST:
            if (
                len(node.targets) == 1
                and isinstance(node.targets[0], ast.Attribute)
                and isinstance(node.targets[0].value, ast.Name)
                and node.targets[0].value.id == "self"
                and node.targets[0].attr in params
            ):
                return ast.copy_location(
                    ast.Assign(
                        targets=node.targets,
                        value=ast.Constant(value=params[node.targets[0].attr]),
                    ),
                    node,
                )
            return self.generic_visit(node)

    tree.body = prefix + new_body
    tree = _SelfParamUpdater().visit(tree)
    ast.fix_missing_locations(tree)
    rendered = ast.unparse(tree)
    validate_strategy_ast(rendered)
    return rendered


def compute_objective_score(metrics: dict[str, Any], objective: str) -> Decimal:
    """Compute optimization ranking score strictly in Decimal."""
    if objective == "total_return":
        return _dec(metrics.get("total_return_pct"))
    if objective == "profit_factor":
        return _dec(metrics.get("profit_factor"))
    if objective == "calmar":
        cagr = _dec(metrics.get("cagr_pct"))
        max_dd = abs(_dec(metrics.get("max_drawdown_pct")))
        denom = max_dd if max_dd > Decimal("0.01") else Decimal("0.01")
        return (cagr / denom).quantize(_Q4, rounding=ROUND_HALF_UP)
    return _dec(metrics.get("sharpe_ratio"))


async def _broadcast_job_event(job_id: str, payload: dict[str, Any]) -> None:
    sockets = list(_JOB_SOCKETS.get(job_id, set()))
    stale: list[WebSocket] = []
    for ws in sockets:
        try:
            await ws.send_json(payload)
        except Exception:
            stale.append(ws)
    for ws in stale:
        _JOB_SOCKETS.get(job_id, set()).discard(ws)


def _job_summary_dict(job: OptimizationJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "project_id": job.project_id,
        "user_id": job.user_id,
        "symbol": job.symbol,
        "timeframe": job.timeframe,
        "mode": job.mode,
        "objective": job.objective,
        "param_space": job.param_space_json,
        "total_runs": job.total_runs,
        "completed_runs": job.completed_runs,
        "failed_runs": job.failed_runs,
        "status": job.status,
        "best_run_id": job.best_run_id,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
    }


def _trial_dict(trial: OptimizationTrial) -> dict[str, Any]:
    return {
        "id": trial.id,
        "job_id": trial.job_id,
        "trial_idx": trial.trial_idx,
        "params": trial.params_json,
        "metrics": trial.metrics_json or {},
        "objective_score": trial.objective_score,
        "logs": trial.logs_json or [],
        "status": trial.status,
        "error": trial.error,
        "created_at": trial.created_at.isoformat(),
    }


def _build_heatmap_2d(
    param_space: list[dict[str, Any]],
    trials: list[OptimizationTrial],
) -> dict[str, Any] | None:
    if len(param_space) < 2:
        return None
    x_name = str(param_space[0]["name"])
    y_name = str(param_space[1]["name"])
    x_vals = sorted(
        {
            t.params_json[x_name]
            for t in trials
            if x_name in t.params_json and t.params_json[x_name] is not None
        }
    )
    y_vals = sorted(
        {
            t.params_json[y_name]
            for t in trials
            if y_name in t.params_json and t.params_json[y_name] is not None
        }
    )
    cells: list[dict[str, Any]] = []
    for t in trials:
        if t.status != "SUCCEEDED" or t.objective_score is None:
            continue
        cells.append(
            {
                "x": t.params_json.get(x_name),
                "y": t.params_json.get(y_name),
                "score": t.objective_score,
                "trial_id": t.id,
                "params": t.params_json,
            }
        )
    return {
        "x_param": x_name,
        "y_param": y_name,
        "x_values": x_vals,
        "y_values": y_vals,
        "cells": cells,
    }


async def execute_optimization_job(
    *,
    job_id: str,
    bars: list[OHLCVBar],
    trial_param_sets: list[dict[str, int | float]],
    session_factory: async_sessionmaker[AsyncSession],
    max_concurrency: int = 4,
) -> None:
    """Execute optimization trials concurrently inside the sandbox worker pool."""
    cancel_event = _JOB_CANCEL_EVENTS.setdefault(job_id, asyncio.Event())
    sem = asyncio.Semaphore(min(max(1, max_concurrency), 6))
    db_lock = asyncio.Lock()

    async with session_factory() as session:
        job = await session.get(OptimizationJob, job_id)
        if job is None:
            return
        if cancel_event.is_set():
            job.status = "CANCELLED"
            await session.commit()
            return
        job.status = "RUNNING"
        await session.commit()
        code = job.code
        symbol = job.symbol
        timeframe = job.timeframe
        objective = job.objective
        cfg = dict(job.config_json or {})

    await _broadcast_job_event(
        job_id,
        {
            "type": "status",
            "job_id": job_id,
            "status": "RUNNING",
            "completed_runs": 0,
            "total_runs": len(trial_param_sets),
        },
    )

    best_score: Decimal | None = None
    best_trial_id: str | None = None

    init_cap_val = json.loads(str(_dec(cfg.get("initial_capital"), default=Decimal("100000"))))
    slip_val = json.loads(str(_dec(cfg.get("slippage_bps"), default=Decimal("5"))))
    comm_pct_val = json.loads(str(_dec(cfg.get("commission_pct"), default=Decimal("0.1"))))
    comm_model = str(cfg.get("commission_model", "binance_spot"))
    india_seg = cfg.get("india_segment")

    async def _run_one(trial_idx: int, params: dict[str, int | float]) -> None:
        nonlocal best_score, best_trial_id
        async with sem:
            if cancel_event.is_set():
                return

            trial_id = str(uuid.uuid4())
            status_val = "SUCCEEDED"
            error_msg: str | None = None
            metrics_dict: dict[str, Any] = {}
            logs_list: list[str] = []
            obj_dec: Decimal | None = None

            try:
                mutated_code = inject_strategy_params(code, params)
                res = await asyncio.to_thread(
                    run_sandboxed_backtest,
                    code=mutated_code,
                    bars=bars,
                    symbol=symbol,
                    timeframe=timeframe,
                    initial_capital=init_cap_val,
                    slippage_bps=slip_val,
                    commission_model=comm_model,
                    commission_pct=comm_pct_val,
                    india_segment=india_seg,
                )
                metrics_dict = res.metrics.model_dump()
                logs_list = list(res.logs)
                obj_dec = compute_objective_score(metrics_dict, objective)
            except (StrategyValidationError, StrategyTimeoutError, ValueError) as exc:
                status_val = "FAILED"
                error_msg = str(exc)
            except Exception as exc:
                status_val = "FAILED"
                error_msg = f"{type(exc).__name__}: {exc}"

            obj_num = _json_num(obj_dec) if obj_dec is not None else None
            async with db_lock, session_factory() as session:
                trial_row = OptimizationTrial(
                    id=trial_id,
                    job_id=job_id,
                    trial_idx=trial_idx,
                    params_json=params,
                    metrics_json=metrics_dict,
                    objective_score=obj_num,
                    logs_json=logs_list,
                    status=status_val,
                    error=error_msg,
                )
                session.add(trial_row)
                job_row = await session.get(OptimizationJob, job_id)
                if job_row is not None:
                    job_row.completed_runs += 1
                    if status_val == "FAILED":
                        job_row.failed_runs += 1
                    elif obj_dec is not None and (best_score is None or obj_dec > best_score):
                        best_score = obj_dec
                        best_trial_id = trial_id
                        job_row.best_run_id = trial_id
                    job_row.updated_at = datetime.now(UTC)
                    snapshot = {
                        "type": "progress",
                        "job_id": job_id,
                        "status": "CANCELLED" if cancel_event.is_set() else job_row.status,
                        "completed_runs": job_row.completed_runs,
                        "failed_runs": job_row.failed_runs,
                        "total_runs": job_row.total_runs,
                        "best_run_id": job_row.best_run_id,
                        "trial": _trial_dict(trial_row),
                    }
                else:
                    snapshot = {"type": "progress", "job_id": job_id}
                await session.commit()

            await _broadcast_job_event(job_id, snapshot)

    try:
        await asyncio.gather(
            *(_run_one(idx, params) for idx, params in enumerate(trial_param_sets)),
            return_exceptions=True,
        )
    finally:
        async with session_factory() as session:
            job_row = await session.get(OptimizationJob, job_id)
            if job_row is not None:
                job_row.status = "CANCELLED" if cancel_event.is_set() else "COMPLETED"
                job_row.updated_at = datetime.now(UTC)
                final_payload = {
                    "type": "done",
                    "job_id": job_id,
                    "status": job_row.status,
                    "completed_runs": job_row.completed_runs,
                    "failed_runs": job_row.failed_runs,
                    "total_runs": job_row.total_runs,
                    "best_run_id": job_row.best_run_id,
                }
                await session.commit()
                await _broadcast_job_event(job_id, final_payload)


async def _authorize_job_access(
    *,
    session: AsyncSession,
    job: OptimizationJob,
    user_id: str | None,
    write: bool = False,
) -> None:
    if job.project_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to access project optimizations.")
        await require_project_role(session, job.project_id, user_id, write=write)
        return
    if job.user_id and job.user_id != user_id:
        raise HTTPException(status_code=404, detail="Optimization job not found.")


@router.post("/api/optimizations", status_code=201, dependencies=[Depends(require_api_auth)])
async def create_optimization_job(
    payload: OptimizationCreateRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    if payload.project_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to optimize a project.")
        await require_project_role(session, payload.project_id, str(user_id), write=True)

    try:
        validate_strategy_ast(payload.code)
        trial_sets, total_combos = build_trial_param_sets(
            param_space=payload.param_space,
            mode=payload.mode,
            max_trials=payload.max_trials,
            seed=payload.seed,
        )
    except (StrategyValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not trial_sets:
        raise HTTPException(status_code=400, detail="Parameter space produced zero trials.")

    clean_symbol = payload.symbol.strip().upper()
    market_registry = request.app.state.market_registry
    try:
        _prov, bars, _status, _fb = await market_registry.get_candles(
            clean_symbol,
            timeframe=payload.timeframe,
            provider_name=payload.provider,
            limit=payload.limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if len(bars) < 2:
        raise HTTPException(status_code=400, detail="Insufficient OHLCV bars for optimization.")

    job_id = str(uuid.uuid4())
    job = OptimizationJob(
        id=job_id,
        project_id=payload.project_id,
        user_id=str(user_id) if user_id else None,
        symbol=clean_symbol,
        timeframe=payload.timeframe,
        mode=payload.mode,
        objective=payload.objective,
        param_space_json=[s.model_dump(mode="json") for s in payload.param_space],
        config_json={
            "initial_capital": str(payload.initial_capital),
            "slippage_bps": str(payload.slippage_bps),
            "commission_model": payload.commission_model,
            "commission_pct": str(payload.commission_pct),
            "india_segment": payload.india_segment,
            "estimated_grid_size": total_combos,
            "seed": payload.seed,
        },
        code=payload.code,
        total_runs=len(trial_sets),
        completed_runs=0,
        failed_runs=0,
        status="PENDING",
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)

    _JOB_CANCEL_EVENTS[job_id] = asyncio.Event()
    session_factory = request.app.state.paper_session_factory
    task = asyncio.create_task(
        execute_optimization_job(
            job_id=job_id,
            bars=bars,
            trial_param_sets=trial_sets,
            session_factory=session_factory,
            max_concurrency=payload.max_concurrency,
        )
    )
    _JOB_TASKS[job_id] = task

    def _cleanup_task(_t: asyncio.Task[None], jid: str = job_id) -> None:
        _JOB_TASKS.pop(jid, None)

    task.add_done_callback(_cleanup_task)
    return _job_summary_dict(job)


@router.get("/api/optimizations", dependencies=[Depends(require_api_auth)])
async def list_optimization_jobs(
    request: Request,
    session: DbSession,
    project_id: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
) -> list[dict[str, Any]]:
    user_id = getattr(request.state, "user_id", None)
    if project_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to view project optimizations.")
        await require_project_role(session, project_id, str(user_id), write=False)

    stmt = select(OptimizationJob).order_by(desc(OptimizationJob.created_at)).limit(limit)
    if project_id:
        stmt = stmt.where(OptimizationJob.project_id == project_id)
    elif user_id:
        stmt = stmt.where((OptimizationJob.user_id == user_id) | OptimizationJob.user_id.is_(None))
    else:
        stmt = stmt.where(OptimizationJob.user_id.is_(None))

    rows = (await session.scalars(stmt)).all()
    return [_job_summary_dict(row) for row in rows]


@router.get("/api/optimizations/{job_id}", dependencies=[Depends(require_api_auth)])
async def get_optimization_job(
    job_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    job = await session.get(OptimizationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Optimization job not found.")
    user_id = getattr(request.state, "user_id", None)
    await _authorize_job_access(session=session, job=job, user_id=user_id)

    trials = (
        await session.scalars(
            select(OptimizationTrial)
            .where(OptimizationTrial.job_id == job_id)
            .order_by(
                desc(OptimizationTrial.objective_score),
                OptimizationTrial.trial_idx.asc(),
            )
        )
    ).all()
    return {
        **_job_summary_dict(job),
        "code": job.code,
        "trials": [_trial_dict(t) for t in trials],
        "heatmap": _build_heatmap_2d(job.param_space_json or [], list(trials)),
    }


@router.post("/api/optimizations/{job_id}/cancel", dependencies=[Depends(require_api_auth)])
async def cancel_optimization_job(
    job_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    job = await session.get(OptimizationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Optimization job not found.")
    user_id = getattr(request.state, "user_id", None)
    await _authorize_job_access(session=session, job=job, user_id=user_id, write=True)

    evt = _JOB_CANCEL_EVENTS.setdefault(job_id, asyncio.Event())
    evt.set()
    if job.status in {"PENDING", "RUNNING"}:
        job.status = "CANCELLED"
        job.updated_at = datetime.now(UTC)
        await session.commit()
    await _broadcast_job_event(
        job_id,
        {
            "type": "status",
            "job_id": job_id,
            "status": job.status,
            "completed_runs": job.completed_runs,
            "total_runs": job.total_runs,
        },
    )
    return _job_summary_dict(job)


@router.websocket("/ws/optimizations/{job_id}")
async def optimization_progress_ws(websocket: WebSocket, job_id: str) -> None:
    if not await verify_websocket_security(websocket):
        await websocket.close(code=1008)
        return

    await websocket.accept()
    _JOB_SOCKETS.setdefault(job_id, set()).add(websocket)
    try:
        session_factory = websocket.app.state.paper_session_factory
        async with session_factory() as session:
            job = await session.get(OptimizationJob, job_id)
            if job is not None:
                await websocket.send_json({"type": "snapshot", **_job_summary_dict(job)})
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    finally:
        with contextlib.suppress(Exception):
            _JOB_SOCKETS.get(job_id, set()).discard(websocket)

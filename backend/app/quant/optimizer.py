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

from deap import base, creator, tools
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
from ..quant_math.dsr import compute_dsr_from_equity_curve
from ..security import require_api_auth, verify_websocket_security
from ..workers.arq_worker import enqueue_optimization_job, get_queue_backend_status
from .wfm import (
    compute_cscv_pbo,
    compute_spp_analysis,
    compute_walk_forward_matrix,
    extract_returns_from_equity,
)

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
    mode: Literal["GRID", "GENETIC", "RANDOM", "WFM"] = "GRID"
    objective: Literal[
        "sharpe", "calmar", "total_return", "profit_factor", "deflated_sharpe"
    ] = "sharpe"
    param_space: list[ParamRangeSpec] = Field(min_length=1, max_length=5)
    max_trials: int = Field(default=36, ge=1, le=100)
    population_size: int = Field(default=8, ge=4, le=40)
    generations: int = Field(default=3, ge=1, le=15)
    crossover_rate: Decimal = Field(default=Decimal("0.7"), ge=Decimal("0.1"), le=Decimal("1.0"))
    mutation_rate: Decimal = Field(default=Decimal("0.25"), ge=Decimal("0.01"), le=Decimal("1.0"))
    elitism: int = Field(default=1, ge=0, le=5)
    wfm_windows: list[int] = Field(default_factory=lambda: [3, 4, 5], min_length=1, max_length=5)
    wfm_oos_ratios: list[Decimal] = Field(
        default_factory=lambda: [Decimal("0.20"), Decimal("0.25"), Decimal("0.33")],
        min_length=1,
        max_length=5,
    )

    @field_validator("wfm_windows")
    @classmethod
    def validate_wfm_windows(cls, values: list[int]) -> list[int]:
        for w in values:
            if w < 2 or w > 8:
                raise ValueError("Each WFM window count must be between 2 and 8.")
        return values

    @field_validator("wfm_oos_ratios")
    @classmethod
    def validate_wfm_oos_ratios(cls, values: list[Decimal]) -> list[Decimal]:
        for r in values:
            if r < Decimal("0.05") or r > Decimal("0.50"):
                raise ValueError("Each WFM OOS ratio must be between 0.05 and 0.50.")
        return values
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
    mode: Literal["GRID", "GENETIC", "RANDOM", "WFM"],
    max_trials: int = 36,
    seed: int = 42,
) -> tuple[list[dict[str, int | float]], int]:
    """Build deterministic GRID, GENETIC seed, WFM, or RANDOM trial parameter combinations."""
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

    if mode == "WFM" and total_combos <= 200:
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


def compute_objective_score(
    metrics: dict[str, Any],
    objective: str,
    *,
    equity_curve: list[dict[str, Any]] | None = None,
    n_trials: int = 1,
) -> Decimal:
    """Compute optimization ranking score strictly in Decimal."""
    if objective == "deflated_sharpe":
        if equity_curve and len(equity_curve) >= 2:
            dsr = compute_dsr_from_equity_curve(
                [pt["value"] for pt in equity_curve],
                n_trials=max(1, n_trials),
            )
            return _dec(dsr.deflated_sharpe_ratio).quantize(_Q4, rounding=ROUND_HALF_UP)
        return _dec(metrics.get("deflated_sharpe_ratio")).quantize(_Q4, rounding=ROUND_HALF_UP)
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
    cfg = dict(job.config_json or {})
    wfm = job.walk_forward_matrix_json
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
        "convergence": cfg.get("convergence", []),
        "best_dsr": cfg.get("best_dsr"),
        "cscv_pbo": cfg.get("cscv_pbo"),
        "dispatch_mode": cfg.get("dispatch_mode", "asyncio_local"),
        "ga_config": cfg.get("ga_config"),
        "spp_summary": job.spp_summary_json,
        "wfm_verdict": wfm.get("verdict") if isinstance(wfm, dict) else None,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
    }


async def _finalize_job_analytics(
    *,
    session: AsyncSession,
    job_id: str,
    job_row: OptimizationJob,
    trial_returns_matrix: list[list[Decimal]],
    best_equity: list[dict[str, Any]],
    n_trials_for_dsr: int,
    extra_config: dict[str, Any] | None = None,
    wfm_matrix: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute final DSR, CSCV PBO, SPP stability, and persist onto OptimizationJob."""
    best_dsr_val = None
    if best_equity and len(best_equity) >= 2:
        dsr_res = compute_dsr_from_equity_curve(
            [pt["value"] for pt in best_equity],
            n_trials=max(1, n_trials_for_dsr),
        )
        best_dsr_val = dsr_res.deflated_sharpe_ratio

    trials = (
        await session.scalars(
            select(OptimizationTrial)
            .where(OptimizationTrial.job_id == job_id)
            .order_by(OptimizationTrial.trial_idx.asc())
        )
    ).all()
    trial_dicts = [_trial_dict(t) for t in trials]
    spp_summary = compute_spp_analysis(trial_dicts, list(job_row.param_space_json or []))
    cscv_pbo = compute_cscv_pbo(trial_returns_matrix) if len(trial_returns_matrix) >= 2 else None

    updated_cfg = dict(job_row.config_json or {})
    if extra_config:
        updated_cfg.update(extra_config)
    updated_cfg["best_dsr"] = best_dsr_val
    if cscv_pbo is not None:
        updated_cfg["cscv_pbo"] = cscv_pbo
    job_row.config_json = updated_cfg
    job_row.spp_summary_json = spp_summary
    if wfm_matrix is not None:
        job_row.walk_forward_matrix_json = wfm_matrix

    return {
        "best_dsr": best_dsr_val,
        "cscv_pbo": cscv_pbo,
        "spp_summary": spp_summary,
        "walk_forward_matrix": wfm_matrix,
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


def _ensure_deap_types() -> None:
    if not hasattr(creator, "QuantLoomFitnessMax"):
        creator.create("QuantLoomFitnessMax", base.Fitness, weights=(1.0,))
    if not hasattr(creator, "QuantLoomIndividual"):
        creator.create("QuantLoomIndividual", list, fitness=creator.QuantLoomFitnessMax)


async def execute_genetic_optimization_job(
    *,
    job_id: str,
    bars: list[OHLCVBar],
    param_space: list[ParamRangeSpec],
    session_factory: async_sessionmaker[AsyncSession],
    population_size: int = 8,
    generations: int = 3,
    crossover_rate: Decimal = Decimal("0.7"),
    mutation_rate: Decimal = Decimal("0.25"),
    elitism: int = 1,
    seed: int = 42,
    max_concurrency: int = 4,
) -> None:
    """Execute multi-generation DEAP Genetic Algorithm search safely inside worker pool."""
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

    axes = [expand_param_values(spec) for spec in param_space]
    names = [spec.name for spec in param_space]
    max_indices = [max(0, len(ax) - 1) for ax in axes]
    max_possible = 1
    for ax in axes:
        max_possible *= max(1, len(ax))
    total_budget = min(max_possible, population_size * generations)

    init_cap_val = json.loads(str(_dec(cfg.get("initial_capital"), default=Decimal("100000"))))
    slip_val = json.loads(str(_dec(cfg.get("slippage_bps"), default=Decimal("5"))))
    comm_pct_val = json.loads(str(_dec(cfg.get("commission_pct"), default=Decimal("0.1"))))
    comm_model = str(cfg.get("commission_model", "binance_spot"))
    india_seg = cfg.get("india_segment")
    cxpb = _json_num(crossover_rate, places=_Q4)
    mutpb = _json_num(mutation_rate, places=_Q4)

    _ensure_deap_types()
    rng = random.Random(seed)
    toolbox = base.Toolbox()
    toolbox.register("mate", tools.cxUniform, indpb=0.5)
    toolbox.register("select", tools.selTournament, tournsize=min(3, population_size))

    eval_cache: dict[tuple[int, ...], tuple[Decimal, dict[str, Any]]] = {}
    trial_returns_matrix: list[list[Decimal]] = []
    best_score: Decimal | None = None
    best_equity: list[dict[str, Any]] = []
    trial_counter = 0
    convergence: list[dict[str, Any]] = []

    def _chromosome_to_params(chrom: list[int]) -> dict[str, int | float]:
        return {
            names[i]: axes[i][max(0, min(chrom[i], max_indices[i]))] for i in range(len(names))
        }

    async def _evaluate_chromosome(chrom: list[int], gen_idx: int) -> tuple[Decimal,]:
        nonlocal best_score, best_equity, trial_counter
        key = tuple(chrom)
        if key in eval_cache:
            return (eval_cache[key][0],)
        if cancel_event.is_set():
            return (Decimal("-9999"),)

        params = _chromosome_to_params(chrom)
        async with sem:
            trial_id = str(uuid.uuid4())
            status_val = "SUCCEEDED"
            error_msg: str | None = None
            metrics_dict: dict[str, Any] = {}
            logs_list: list[str] = []
            obj_dec = Decimal("-9999")
            eq_curve: list[dict[str, Any]] = []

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
                dumped = res.model_dump()
                metrics_dict = dict(dumped.get("metrics") or {})
                eq_curve = list(dumped.get("equity_curve") or [])
                if len(eq_curve) >= 2:
                    trial_returns_matrix.append(extract_returns_from_equity(eq_curve))
                logs_list = [f"[GEN {gen_idx}] {line}" for line in list(dumped.get("logs") or [])]
                obj_dec = compute_objective_score(
                    metrics_dict,
                    objective,
                    equity_curve=eq_curve,
                    n_trials=max(1, total_budget),
                )
            except (StrategyValidationError, StrategyTimeoutError, ValueError) as exc:
                status_val = "FAILED"
                error_msg = str(exc)
            except Exception as exc:
                status_val = "FAILED"
                error_msg = f"{type(exc).__name__}: {exc}"

            eval_cache[key] = (obj_dec, metrics_dict)
            if status_val == "SUCCEEDED" and len(eq_curve) >= 2:
                trial_returns_matrix.append(extract_returns_from_equity(eq_curve))
            async with db_lock, session_factory() as session:
                current_idx = trial_counter
                trial_counter += 1
                obj_num = _json_num(obj_dec) if status_val == "SUCCEEDED" else None
                trial_row = OptimizationTrial(
                    id=trial_id,
                    job_id=job_id,
                    trial_idx=current_idx,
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
                    job_row.total_runs = max(job_row.total_runs, job_row.completed_runs)
                    if status_val == "FAILED":
                        job_row.failed_runs += 1
                    elif status_val == "SUCCEEDED" and (
                        best_score is None or obj_dec > best_score
                    ):
                        best_score = obj_dec
                        best_equity = eq_curve
                        job_row.best_run_id = trial_id
                    job_row.updated_at = datetime.now(UTC)
                    snapshot = {
                        "type": "progress",
                        "job_id": job_id,
                        "generation": gen_idx,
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
            return (obj_dec,)

    try:
        population = [
            creator.QuantLoomIndividual(
                [rng.randint(0, max_indices[i]) for i in range(len(names))]
            )
            for _ in range(population_size)
        ]

        for gen in range(1, generations + 1):
            if cancel_event.is_set():
                break
            scores = await asyncio.gather(
                *(_evaluate_chromosome(ind, gen) for ind in population),
                return_exceptions=False,
            )
            valid_scores: list[Decimal] = []
            for ind, fit in zip(population, scores, strict=True):
                fit_dec = fit[0]
                ind.fitness.values = (_json_num(fit_dec),)
                if fit_dec > Decimal("-9000"):
                    valid_scores.append(fit_dec)

            gen_best = max(valid_scores) if valid_scores else _ZERO
            gen_avg = (
                sum(valid_scores, _ZERO) / Decimal(len(valid_scores)) if valid_scores else _ZERO
            )
            convergence.append(
                {
                    "generation": gen,
                    "best_score": _json_num(gen_best, places=_Q4),
                    "avg_score": _json_num(gen_avg, places=_Q4),
                    "evaluated": len(eval_cache),
                }
            )
            await _broadcast_job_event(
                job_id,
                {
                    "type": "generation",
                    "job_id": job_id,
                    "generation": gen,
                    "convergence": convergence,
                },
            )

            if gen == generations or cancel_event.is_set():
                break

            elite = tools.selBest(population, min(elitism, len(population)))
            selected = toolbox.select(population, len(population) - len(elite))
            offspring = [toolbox.clone(ind) for ind in selected]
            for i in range(0, len(offspring) - 1, 2):
                if rng.random() < cxpb:
                    toolbox.mate(offspring[i], offspring[i + 1])
                    del offspring[i].fitness.values
                    del offspring[i + 1].fitness.values
            for mutant in offspring:
                if rng.random() < mutpb:
                    for k in range(len(mutant)):
                        if rng.random() < mutpb and max_indices[k] > 0:
                            mutant[k] = rng.randint(0, max_indices[k])
                    del mutant.fitness.values
            population = [toolbox.clone(e) for e in elite] + offspring
    finally:
        async with session_factory() as session:
            job_row = await session.get(OptimizationJob, job_id)
            if job_row is not None:
                job_row.total_runs = max(job_row.completed_runs, 1)
                job_row.status = "CANCELLED" if cancel_event.is_set() else "COMPLETED"
                analytics = await _finalize_job_analytics(
                    session=session,
                    job_id=job_id,
                    job_row=job_row,
                    trial_returns_matrix=trial_returns_matrix,
                    best_equity=best_equity,
                    n_trials_for_dsr=max(1, len(eval_cache)),
                    extra_config={"convergence": convergence},
                )
                job_row.updated_at = datetime.now(UTC)
                final_payload = {
                    "type": "done",
                    "job_id": job_id,
                    "status": job_row.status,
                    "completed_runs": job_row.completed_runs,
                    "failed_runs": job_row.failed_runs,
                    "total_runs": job_row.total_runs,
                    "best_run_id": job_row.best_run_id,
                    "convergence": convergence,
                    "best_dsr": analytics["best_dsr"],
                    "cscv_pbo": analytics["cscv_pbo"],
                    "spp_summary": analytics["spp_summary"],
                }
                await session.commit()
                await _broadcast_job_event(job_id, final_payload)


async def execute_optimization_job(
    *,
    job_id: str,
    bars: list[OHLCVBar],
    trial_param_sets: list[dict[str, int | float]],
    session_factory: async_sessionmaker[AsyncSession],
    max_concurrency: int = 4,
    mark_complete: bool = True,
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
    best_equity: list[dict[str, Any]] = []
    trial_returns_matrix: list[list[Decimal]] = []

    init_cap_val = json.loads(str(_dec(cfg.get("initial_capital"), default=Decimal("100000"))))
    slip_val = json.loads(str(_dec(cfg.get("slippage_bps"), default=Decimal("5"))))
    comm_pct_val = json.loads(str(_dec(cfg.get("commission_pct"), default=Decimal("0.1"))))
    comm_model = str(cfg.get("commission_model", "binance_spot"))
    india_seg = cfg.get("india_segment")

    async def _run_one(trial_idx: int, params: dict[str, int | float]) -> None:
        nonlocal best_score, best_trial_id, best_equity
        async with sem:
            if cancel_event.is_set():
                return

            trial_id = str(uuid.uuid4())
            status_val = "SUCCEEDED"
            error_msg: str | None = None
            metrics_dict: dict[str, Any] = {}
            logs_list: list[str] = []
            obj_dec: Decimal | None = None
            eq_curve: list[dict[str, Any]] = []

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
                dumped = res.model_dump()
                metrics_dict = dict(dumped.get("metrics") or {})
                eq_curve = list(dumped.get("equity_curve") or [])
                if len(eq_curve) >= 2:
                    trial_returns_matrix.append(extract_returns_from_equity(eq_curve))
                logs_list = list(res.logs)
                obj_dec = compute_objective_score(
                    metrics_dict,
                    objective,
                    equity_curve=eq_curve,
                    n_trials=max(1, len(trial_param_sets)),
                )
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
                        best_equity = eq_curve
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
                if cancel_event.is_set():
                    job_row.status = "CANCELLED"
                elif mark_complete:
                    job_row.status = "COMPLETED"
                analytics = await _finalize_job_analytics(
                    session=session,
                    job_id=job_id,
                    job_row=job_row,
                    trial_returns_matrix=trial_returns_matrix,
                    best_equity=best_equity,
                    n_trials_for_dsr=max(1, len(trial_param_sets)),
                )
                job_row.updated_at = datetime.now(UTC)
                final_payload = {
                    "type": "done" if mark_complete or cancel_event.is_set() else "trials_done",
                    "job_id": job_id,
                    "status": job_row.status,
                    "completed_runs": job_row.completed_runs,
                    "failed_runs": job_row.failed_runs,
                    "total_runs": job_row.total_runs,
                    "best_run_id": job_row.best_run_id,
                    "best_dsr": analytics["best_dsr"],
                    "cscv_pbo": analytics["cscv_pbo"],
                    "spp_summary": analytics["spp_summary"],
                }
                await session.commit()
                await _broadcast_job_event(job_id, final_payload)


async def execute_wfm_optimization_job(
    *,
    job_id: str,
    bars: list[OHLCVBar],
    trial_param_sets: list[dict[str, int | float]],
    session_factory: async_sessionmaker[AsyncSession],
    window_counts: tuple[int, ...] = (3, 4, 5),
    oos_ratios: tuple[Decimal, ...] = (Decimal("0.20"), Decimal("0.25"), Decimal("0.33")),
    max_concurrency: int = 4,
) -> None:
    """Run parameter trials + full multi-grid Walk-Forward Matrix + SPP/CSCV PBO analysis."""
    await execute_optimization_job(
        job_id=job_id,
        bars=bars,
        trial_param_sets=trial_param_sets,
        session_factory=session_factory,
        max_concurrency=max_concurrency,
        mark_complete=False,
    )
    cancel_event = _JOB_CANCEL_EVENTS.setdefault(job_id, asyncio.Event())
    if cancel_event.is_set():
        return

    async with session_factory() as session:
        job_row = await session.get(OptimizationJob, job_id)
        if job_row is None:
            return
        code = job_row.code
        symbol = job_row.symbol
        timeframe = job_row.timeframe
        objective = job_row.objective
        cfg = dict(job_row.config_json or {})
        top_trials = (
            await session.scalars(
                select(OptimizationTrial)
                .where(
                    OptimizationTrial.job_id == job_id,
                    OptimizationTrial.status == "SUCCEEDED",
                )
                .order_by(desc(OptimizationTrial.objective_score))
                .limit(6)
            )
        ).all()
        wfm_candidates = [dict(t.params_json) for t in top_trials] or trial_param_sets[:6]

    init_cap_val = json.loads(str(_dec(cfg.get("initial_capital"), default=Decimal("100000"))))
    slip_val = json.loads(str(_dec(cfg.get("slippage_bps"), default=Decimal("5"))))
    comm_pct_val = json.loads(str(_dec(cfg.get("commission_pct"), default=Decimal("0.1"))))
    comm_model = str(cfg.get("commission_model", "binance_spot"))
    india_seg = cfg.get("india_segment")

    wfm_matrix: dict[str, Any] | None = None
    try:
        wfm_matrix = await asyncio.to_thread(
            compute_walk_forward_matrix,
            code=code,
            bars=bars,
            param_sets=wfm_candidates,
            symbol=symbol,
            timeframe=timeframe,
            objective=objective,
            window_counts=window_counts,
            oos_ratios=oos_ratios,
            initial_capital=init_cap_val,
            slippage_bps=slip_val,
            commission_model=comm_model,
            commission_pct=comm_pct_val,
            india_segment=india_seg,
            code_renderer=inject_strategy_params,
        )
    finally:
        async with session_factory() as session:
            job_row = await session.get(OptimizationJob, job_id)
            if job_row is not None:
                job_row.status = "CANCELLED" if cancel_event.is_set() else "COMPLETED"
                if wfm_matrix is not None:
                    job_row.walk_forward_matrix_json = wfm_matrix
                job_row.updated_at = datetime.now(UTC)
                updated_cfg = dict(job_row.config_json or {})
                await session.commit()
                await _broadcast_job_event(
                    job_id,
                    {
                        "type": "done",
                        "job_id": job_id,
                        "status": job_row.status,
                        "completed_runs": job_row.completed_runs,
                        "failed_runs": job_row.failed_runs,
                        "total_runs": job_row.total_runs,
                        "best_run_id": job_row.best_run_id,
                        "best_dsr": updated_cfg.get("best_dsr"),
                        "cscv_pbo": updated_cfg.get("cscv_pbo"),
                        "spp_summary": job_row.spp_summary_json,
                        "walk_forward_matrix": job_row.walk_forward_matrix_json,
                    },
                )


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

    initial_dispatch = str(get_queue_backend_status().get("backend", "asyncio_local"))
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
            "dispatch_mode": initial_dispatch,
            "ga_config": {
                "population_size": payload.population_size,
                "generations": payload.generations,
                "crossover_rate": str(payload.crossover_rate),
                "mutation_rate": str(payload.mutation_rate),
                "elitism": payload.elitism,
            }
            if payload.mode == "GENETIC"
            else None,
            "wfm_config": {
                "windows": payload.wfm_windows,
                "oos_ratios": [str(r) for r in payload.wfm_oos_ratios],
            }
            if payload.mode == "WFM"
            else None,
            "convergence": [],
        },
        code=payload.code,
        total_runs=(
            min(total_combos, payload.population_size * payload.generations)
            if payload.mode == "GENETIC"
            else len(trial_sets)
        ),
        completed_runs=0,
        failed_runs=0,
        status="PENDING",
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)

    _JOB_CANCEL_EVENTS[job_id] = asyncio.Event()
    session_factory = request.app.state.paper_session_factory
    dispatch_mode = await enqueue_optimization_job(
        job_id=job_id,
        mode=payload.mode,
        bars=bars,
        param_space=payload.param_space,
        trial_sets=trial_sets,
        session_factory=session_factory,
        ga_options={
            "population_size": payload.population_size,
            "generations": payload.generations,
            "crossover_rate": str(payload.crossover_rate),
            "mutation_rate": str(payload.mutation_rate),
            "elitism": payload.elitism,
            "seed": payload.seed,
        },
        wfm_options={
            "window_counts": payload.wfm_windows,
            "oos_ratios": [str(r) for r in payload.wfm_oos_ratios],
        },
        max_concurrency=payload.max_concurrency,
        task_registry=_JOB_TASKS,
    )
    if dispatch_mode != initial_dispatch:
        fresh_job = await session.get(OptimizationJob, job_id)
        if fresh_job is not None:
            updated_cfg = dict(fresh_job.config_json or {})
            updated_cfg["dispatch_mode"] = dispatch_mode
            fresh_job.config_json = updated_cfg
            await session.commit()
            await session.refresh(fresh_job)
            return _job_summary_dict(fresh_job)
    return _job_summary_dict(job)


@router.get("/api/optimizations/queue-status", dependencies=[Depends(require_api_auth)])
async def optimization_queue_status() -> dict[str, Any]:
    """Report ARQ/Valkey vs local bounded asyncio worker queue status."""
    return get_queue_backend_status()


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
        "walk_forward_matrix": job.walk_forward_matrix_json,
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

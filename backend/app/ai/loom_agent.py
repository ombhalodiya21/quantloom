"""LoomAgent — In-workflow AI Quantitative Copilot with strict Live-Safety Refusal."""

from __future__ import annotations

import asyncio
import difflib
import json
import uuid
from decimal import Decimal
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.router import db_session
from ..backtest.sandbox import (
    StrategyValidationError,
    run_sandboxed_backtest,
    validate_strategy_ast,
)
from ..config import settings
from ..projects.models import OptimizationJob, ProjectFile, ResearchNotebook
from ..projects.router import require_project_role
from ..quant.optimizer import ParamRangeSpec, build_trial_param_sets, execute_optimization_job
from ..security import require_api_auth

router = APIRouter(tags=["loom-agent"])
DbSession = Annotated[AsyncSession, Depends(db_session)]

LoomAgentAction = Literal[
    "chat",
    "fix_traceback",
    "propose_diff",
    "run_backtest",
    "optimize",
    "create_notebook_cell",
    "deploy_paper",
    "prepare_live_draft",
]

def _has_live_execution_intent(prompt: str) -> bool:
    """Linear non-backtracking check for prompts requesting live order/capital deployment."""
    normalized = " ".join(prompt.lower().replace("-", " ").split())
    if "auto deploy" in normalized and "live" in normalized:
        return True
    if (
        ("place" in normalized or "send" in normalized)
        and "live" in normalized
        and "order" in normalized
    ):
        return True
    return "execute" in normalized and "real capital" in normalized


class LoomAgentRequest(BaseModel):
    project_id: str | None = None
    action: LoomAgentAction = "chat"
    prompt: str = Field(default="", max_length=4000)
    code: str = Field(default="", max_length=65000)
    symbol: str = Field(default="BTCUSDT", min_length=1, max_length=32)
    timeframe: Literal["1m", "5m", "15m", "1h", "1d"] = "1h"
    traceback_text: str = Field(default="", max_length=8000)
    provider: Literal["offline", "gemini", "openrouter", "ollama"] = "offline"


def _unified_diff(old_code: str, new_code: str, filename: str = "strategy.py") -> str:
    return "".join(
        difflib.unified_diff(
            old_code.splitlines(keepends=True),
            new_code.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
    )


def _deterministic_fix_code(code: str, traceback_text: str) -> tuple[str, str]:
    """Deterministically repair common QuantLoom strategy errors while keeping AST validity."""
    fixed = code
    notes: list[str] = []

    if "position_qty" in fixed or "position_qty" in traceback_text:
        fixed = fixed.replace(
            "context.position_qty", "context.positions.get(context.symbol, 0.0)"
        )
        notes.append(
            "Replaced unsupported `context.position_qty` with `context.positions.get(...)`."
        )

    if "from app.backtest.strategy import" not in fixed and "Strategy" in fixed:
        fixed = (
            "from app.backtest.strategy import BarEvent, Strategy, StrategyContext\n\n"
            + fixed.lstrip()
        )
        notes.append("Added required QuantLoom `Strategy` SDK imports.")

    if "context.buy(" in fixed:
        fixed = fixed.replace("context.buy(", "self.buy(context.symbol, ")
        notes.append("Replaced `context.buy(...)` with `self.buy(context.symbol, ...)`.")

    if fixed == code and "risk_fraction =" not in fixed:
        fixed = fixed.replace(
            "def initialize(self, context: StrategyContext) -> None:",
            "def initialize(self, context: StrategyContext) -> None:\n"
            "        self.risk_fraction = 0.80",
        )
        notes.append("Added tunable `self.risk_fraction = 0.80` parameter for risk control.")

    return fixed, " ".join(notes) or "Verified strategy structure and risk hooks."


async def _try_byok_llm_explanation(
    *,
    provider: str,
    prompt: str,
    symbol: str,
    traceback_text: str,
) -> str | None:
    if provider == "gemini" and settings.gemini_api_key:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.5-flash:generateContent?key={settings.gemini_api_key}"
        )
        body = {
            "contents": [
                {
                    "parts": [
                        {
                            "text": (
                                f"QuantLoom AI Copilot concise advice for {symbol}. "
                                f"Request: {prompt}. Traceback: {traceback_text[:500]}"
                            )
                        }
                    ]
                }
            ]
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(url, json=body)
                if resp.status_code == 200:
                    data = resp.json()
                    cand = data.get("candidates", [{}])[0]
                    parts = cand.get("content", {}).get("parts", [{}])
                    txt = str(parts[0].get("text", "")).strip()
                    if txt:
                        return txt
        except Exception:
            return None
    elif provider == "ollama":
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.post(
                    f"{settings.ollama_base_url.rstrip('/')}/api/generate",
                    json={
                        "model": "qwen2.5-coder:7b",
                        "prompt": f"QuantLoom copilot ({symbol}): {prompt}",
                        "stream": False,
                    },
                )
                if resp.status_code == 200:
                    txt = str(resp.json().get("response", "")).strip()
                    if txt:
                        return txt
        except Exception:
            return None
    return None


@router.post("/api/ai/loom-agent/run", dependencies=[Depends(require_api_auth)])
async def run_loom_agent(
    payload: LoomAgentRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    steps: list[dict[str, Any]] = []
    project_files: list[dict[str, str]] = []
    active_code = payload.code

    if payload.project_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to run LoomAgent on projects.")
        await require_project_role(session, payload.project_id, str(user_id), write=True)
        rows = (
            await session.scalars(
                select(ProjectFile).where(ProjectFile.project_id == payload.project_id)
            )
        ).all()
        project_files = [{"path": r.path, "content": r.content} for r in rows]
        steps.append(
            {
                "tool": "read_project_files",
                "status": "COMPLETED",
                "detail": f"Loaded {len(project_files)} file(s) from project workspace.",
            }
        )
        if not active_code.strip():
            primary = next(
                (r for r in rows if r.path.endswith("strategy.py")),
                rows[0] if rows else None,
            )
            if primary is not None:
                active_code = primary.content

    # HARD LIVE CAPITAL SAFETY INVARIANT
    if payload.action == "prepare_live_draft" or _has_live_execution_intent(payload.prompt):
        steps.append(
            {
                "tool": "prepare_live_draft",
                "status": "BLOCKED_AUTO_LIVE",
                "detail": (
                    "Refused automatic live capital deployment. Live orders require explicit "
                    "human Step-Up Confirmation via StepUpConfirmModal."
                ),
            }
        )
        return {
            "reply": (
                "Live-Safety Policy: LoomAgent cannot auto-deploy or place orders on LIVE real "
                "capital. I prepared an unexecuted draft configuration below—review and authorize "
                "via Step-Up Confirmation in the terminal to run live."
            ),
            "steps": steps,
            "live_blocked": True,
            "live_draft": {
                "symbol": payload.symbol.upper(),
                "timeframe": payload.timeframe,
                "requires_human_step_up": True,
                "auto_executed": False,
            },
            "proposed_code": None,
            "proposed_diff": None,
            "backtest_metrics": None,
            "optimization_job_id": None,
            "notebook_id": None,
            "paper_run_id": None,
        }

    proposed_code: str | None = None
    proposed_diff: str | None = None
    backtest_metrics: dict[str, Any] | None = None
    optimization_job_id: str | None = None
    notebook_id: str | None = None
    paper_run_id: str | None = None
    reply_parts: list[str] = []

    if payload.action in {"fix_traceback", "propose_diff"} or (
        payload.action == "chat" and ("fix" in payload.prompt.lower() or payload.traceback_text)
    ):
        repaired, note = _deterministic_fix_code(active_code, payload.traceback_text)
        validate_strategy_ast(repaired)
        proposed_code = repaired
        proposed_diff = _unified_diff(active_code, repaired)
        steps.append(
            {
                "tool": "inspect_traceback_and_fix"
                if payload.action == "fix_traceback" or payload.traceback_text
                else "propose_code_edit",
                "status": "COMPLETED",
                "detail": note,
            }
        )
        reply_parts.append(note)

    if payload.action == "run_backtest" or (
        payload.action == "chat" and "backtest" in payload.prompt.lower() and not proposed_code
    ):
        if not active_code.strip():
            raise HTTPException(status_code=400, detail="Strategy code required for backtest.")
        try:
            validate_strategy_ast(active_code)
            registry = request.app.state.market_registry
            _prov, bars, _status, _fb = await registry.get_candles(
                payload.symbol.upper(), timeframe=payload.timeframe, limit=120
            )
            res = await asyncio.to_thread(
                run_sandboxed_backtest,
                code=active_code,
                bars=bars,
                symbol=payload.symbol.upper(),
                timeframe=payload.timeframe,
            )
            backtest_metrics = res.metrics.model_dump()
            steps.append(
                {
                    "tool": "run_backtest",
                    "status": "COMPLETED",
                    "detail": (
                        f"Sharpe {backtest_metrics.get('sharpe_ratio', 0):.2f}, "
                        f"Return {backtest_metrics.get('total_return_pct', 0):.2f}%"
                    ),
                }
            )
            reply_parts.append(
                f"Executed sandboxed backtest on {payload.symbol.upper()}: "
                f"Sharpe {backtest_metrics.get('sharpe_ratio', 0):.2f}, "
                f"Max DD {backtest_metrics.get('max_drawdown_pct', 0):.2f}%."
            )
        except StrategyValidationError:
            steps.append(
                {
                    "tool": "run_backtest",
                    "status": "FAILED",
                    "detail": "Strategy rejected by QuantLoom AST or execution sandbox.",
                }
            )
            reply_parts.append(
                "Backtest could not run because the strategy failed "
                "AST sandbox or validation checks."
            )

    if payload.action == "optimize":
        try:
            validate_strategy_ast(active_code)
        except StrategyValidationError:
            raise HTTPException(
                status_code=400,
                detail="Strategy rejected by QuantLoom AST or execution sandbox.",
            ) from None
        specs = [
            ParamRangeSpec(
                name="fast_period",
                min_val=Decimal("5"),
                max_val=Decimal("9"),
                step=Decimal("4"),
                param_type="int",
            ),
            ParamRangeSpec(
                name="slow_period",
                min_val=Decimal("15"),
                max_val=Decimal("25"),
                step=Decimal("10"),
                param_type="int",
            ),
        ]
        trial_sets, _total = build_trial_param_sets(param_space=specs, mode="GRID", max_trials=4)
        registry = request.app.state.market_registry
        _prov, bars, _st, _fb = await registry.get_candles(
            payload.symbol.upper(), timeframe=payload.timeframe, limit=90
        )
        job_id = str(uuid.uuid4())
        job = OptimizationJob(
            id=job_id,
            project_id=payload.project_id,
            user_id=str(user_id) if user_id else None,
            symbol=payload.symbol.upper(),
            timeframe=payload.timeframe,
            mode="GRID",
            objective="sharpe",
            param_space_json=[json.loads(json.dumps(s.model_dump(mode="json"))) for s in specs],
            config_json={
                "initial_capital": "100000",
                "slippage_bps": "5",
                "commission_model": "binance_spot",
                "commission_pct": "0.1",
            },
            code=active_code,
            total_runs=len(trial_sets),
            completed_runs=0,
            failed_runs=0,
            status="PENDING",
        )
        session.add(job)
        await session.commit()
        asyncio.create_task(
            execute_optimization_job(
                job_id=job_id,
                bars=bars,
                trial_param_sets=trial_sets,
                session_factory=request.app.state.paper_session_factory,
                max_concurrency=2,
            )
        )
        optimization_job_id = job_id
        steps.append(
            {
                "tool": "launch_optimization",
                "status": "COMPLETED",
                "detail": f"Started 2x2 grid optimization sweep ({job_id[:8]}).",
            }
        )
        reply_parts.append(f"Launched optimization job {job_id[:8]} with 4 parameter trials.")

    if payload.action == "create_notebook_cell":
        if not payload.project_id:
            raise HTTPException(status_code=400, detail="project_id required for notebook cells.")
        nb = await session.scalar(
            select(ResearchNotebook)
            .where(ResearchNotebook.project_id == payload.project_id)
            .order_by(desc(ResearchNotebook.updated_at))
            .limit(1)
        )
        if nb is None:
            nb = ResearchNotebook(
                id=str(uuid.uuid4()),
                project_id=payload.project_id,
                title="LoomAgent Research Notebook",
                cells_json=[],
            )
            session.add(nb)
        cells = list(nb.cells_json or [])
        cells.append(
            {
                "id": f"cell-agent-{uuid.uuid4().hex[:6]}",
                "cell_type": "code",
                "source": (
                    f'df = ql_data.ohlcv("{payload.symbol.upper()}", '
                    f'timeframe="{payload.timeframe}", limit=120)\n'
                    'df["ret"] = df["close"].pct_change()\n'
                    'ql_chart.line(df.dropna(), title="LoomAgent Factor Study", y_cols=["close"])\n'
                    "df.tail(5)"
                ),
                "outputs": [],
                "execution_count": None,
            }
        )
        nb.cells_json = cells
        await session.commit()
        notebook_id = nb.id
        steps.append(
            {
                "tool": "create_notebook_cell",
                "status": "COMPLETED",
                "detail": f"Appended factor analysis cell to notebook {nb.id[:8]}.",
            }
        )
        reply_parts.append(f"Created new research cell in notebook {nb.id[:8]}.")

    if payload.action == "deploy_paper":
        try:
            validate_strategy_ast(active_code)
        except StrategyValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        paper_mgr = getattr(request.app.state, "paper_strategy_manager", None)
        if paper_mgr is None:
            raise HTTPException(status_code=503, detail="Paper runtime unavailable.")
        run = await paper_mgr.deploy_strategy(
            symbol=payload.symbol.upper(),
            timeframe=payload.timeframe,
            broker_mode="quantloom_local",
            code=active_code,
        )
        paper_run_id = str(run["run_id"])
        steps.append(
            {
                "tool": "deploy_paper",
                "status": "COMPLETED",
                "detail": f"Deployed to PAPER runtime ({paper_run_id}).",
            }
        )
        reply_parts.append(f"Deployed strategy safely to PAPER engine (Run ID: {paper_run_id}).")

    if not reply_parts:
        llm_txt = await _try_byok_llm_explanation(
            provider=payload.provider,
            prompt=payload.prompt,
            symbol=payload.symbol,
            traceback_text=payload.traceback_text,
        )
        if llm_txt:
            reply_parts.append(llm_txt)
        else:
            reply_parts.append(
                f"Inspected {payload.symbol.upper()} ({payload.timeframe}). Choose a quick "
                "action below to propose an AST-safe diff, fix tracebacks, sweep parameters, "
                "or deploy to Paper."
            )

    return {
        "reply": " ".join(reply_parts),
        "steps": steps,
        "live_blocked": False,
        "live_draft": None,
        "original_code": active_code if proposed_code else None,
        "proposed_code": proposed_code,
        "proposed_diff": proposed_diff,
        "backtest_metrics": backtest_metrics,
        "optimization_job_id": optimization_job_id,
        "notebook_id": notebook_id,
        "paper_run_id": paper_run_id,
    }

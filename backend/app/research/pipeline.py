"""Parallel Research Pipeline Kanban APIs & 1-click Project/Notebook spawner."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.router import db_session
from ..projects.models import (
    BacktestRun,
    OrgMember,
    Project,
    ProjectFile,
    ResearchIdea,
    ResearchNotebook,
)
from ..projects.router import require_project_role
from ..security import require_api_auth
from .notebooks import DEFAULT_NOTEBOOK_CELLS

router = APIRouter(tags=["research-pipeline"])
DbSession = Annotated[AsyncSession, Depends(db_session)]

ResearchStage = Literal[
    "IDEATION",
    "RESEARCH",
    "BACKTESTING",
    "VALIDATION",
    "PAPER",
    "LIVE",
    "ARCHIVED",
]
AssetClass = Literal["CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"]
PriorityLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
VerdictType = Literal["PAPER-READY", "REJECTED"]

_SYMBOL_BY_ASSET: dict[str, str] = {
    "CRYPTO": "BTCUSDT",
    "INDIA_NSE_NFO": "^NSEI",
    "US_EQUITIES": "SPY",
}


class IdeaCreateRequest(BaseModel):
    org_id: str | None = None
    project_id: str | None = None
    title: str = Field(min_length=1, max_length=160)
    hypothesis: str = Field(default="", max_length=4000)
    asset_class: AssetClass = "CRYPTO"
    stage: ResearchStage = "IDEATION"
    priority: PriorityLevel = "MEDIUM"
    scorecard_verdict: VerdictType | None = None
    notes: str = Field(default="", max_length=8000)


class IdeaPatchRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    hypothesis: str | None = Field(default=None, max_length=4000)
    asset_class: AssetClass | None = None
    stage: ResearchStage | None = None
    priority: PriorityLevel | None = None
    project_id: str | None = None
    linked_notebook_id: str | None = None
    latest_backtest_id: str | None = None
    scorecard_verdict: VerdictType | None = None
    notes: str | None = Field(default=None, max_length=8000)


def _starter_strategy_source(idea: ResearchIdea) -> str:
    symbol = _SYMBOL_BY_ASSET.get(idea.asset_class, "BTCUSDT")
    return f'''"""Auto-generated from Research Idea: {idea.title}"""
from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class HypothesisStrategy(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.fast_period = 9
        self.slow_period = 21
        self.fast_ema = None
        self.slow_ema = None
        context.log("Initialized hypothesis on {symbol}")

    def _update_ema(self, prev, price: float, period: int) -> float:
        alpha = 2.0 / (period + 1)
        return price if prev is None else (price - prev) * alpha + prev

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        self.fast_ema = self._update_ema(self.fast_ema, bar.close, self.fast_period)
        self.slow_ema = self._update_ema(self.slow_ema, bar.close, self.slow_period)
        if len(context.history) < self.slow_period:
            return
        qty_held = context.positions.get(context.symbol, 0.0)
        if self.fast_ema > self.slow_ema and qty_held <= 0.0:
            order_qty = round((context.cash * 0.9) / max(bar.close, 1e-6), 4)
            if order_qty > 0:
                self.buy(context.symbol, order_qty, order_type="MARKET")
        elif self.fast_ema < self.slow_ema and qty_held > 0.0:
            self.sell(context.symbol, qty_held, order_type="MARKET")
'''


async def _idea_view(session: AsyncSession, idea: ResearchIdea) -> dict[str, Any]:
    sharpe: float | None = None
    max_drawdown: float | None = None
    if idea.latest_backtest_id:
        run = await session.get(BacktestRun, idea.latest_backtest_id)
        if run is not None:
            sharpe = run.sharpe
            max_drawdown = run.max_drawdown
    if sharpe is None and idea.project_id:
        proj = await session.get(Project, idea.project_id)
        if proj is not None:
            sharpe = proj.last_sharpe
            max_drawdown = proj.last_max_drawdown

    return {
        "id": idea.id,
        "org_id": idea.org_id,
        "owner_id": idea.owner_id,
        "project_id": idea.project_id,
        "title": idea.title,
        "hypothesis": idea.hypothesis,
        "asset_class": idea.asset_class,
        "stage": idea.stage,
        "priority": idea.priority,
        "linked_notebook_id": idea.linked_notebook_id,
        "latest_backtest_id": idea.latest_backtest_id,
        "scorecard_verdict": idea.scorecard_verdict,
        "latest_sharpe": sharpe,
        "latest_max_drawdown": max_drawdown,
        "notes": idea.notes,
        "created_at": idea.created_at.isoformat(),
        "updated_at": idea.updated_at.isoformat(),
    }


async def _authorize_idea(
    session: AsyncSession, idea_id: str, user_id: str | None, *, write: bool
) -> ResearchIdea:
    idea = await session.get(ResearchIdea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Research idea not found.")
    if idea.org_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to access org research pipeline.")
        member = await session.get(OrgMember, (idea.org_id, user_id))
        if member is None:
            raise HTTPException(status_code=404, detail="Research idea not found.")
        if write and member.role not in {"OWNER", "ADMIN", "QUANT"}:
            raise HTTPException(status_code=403, detail="Viewer role cannot modify pipeline.")
        return idea
    if idea.owner_id and idea.owner_id != user_id:
        raise HTTPException(status_code=404, detail="Research idea not found.")
    return idea


@router.get("/api/pipeline/ideas", dependencies=[Depends(require_api_auth)])
async def list_pipeline_ideas(
    request: Request,
    session: DbSession,
    stage: Annotated[ResearchStage | None, Query()] = None,
    asset_class: Annotated[AssetClass | None, Query()] = None,
    search: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    user_id = getattr(request.state, "user_id", None)
    stmt = select(ResearchIdea).order_by(desc(ResearchIdea.updated_at))
    if user_id:
        org_ids = select(OrgMember.org_id).where(OrgMember.user_id == str(user_id))
        stmt = stmt.where(
            (ResearchIdea.owner_id == str(user_id))
            | ResearchIdea.owner_id.is_(None)
            | ResearchIdea.org_id.in_(org_ids)
        )
    else:
        stmt = stmt.where(ResearchIdea.owner_id.is_(None), ResearchIdea.org_id.is_(None))

    if stage:
        stmt = stmt.where(ResearchIdea.stage == stage)
    if asset_class:
        stmt = stmt.where(ResearchIdea.asset_class == asset_class)

    rows = (await session.scalars(stmt)).all()
    if search:
        needle = search.strip().lower()
        rows = [
            r
            for r in rows
            if needle in r.title.lower()
            or needle in r.hypothesis.lower()
            or needle in r.notes.lower()
        ]
    return [await _idea_view(session, row) for row in rows]


@router.post("/api/pipeline/ideas", status_code=201, dependencies=[Depends(require_api_auth)])
async def create_pipeline_idea(
    payload: IdeaCreateRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    if payload.org_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to create org pipeline ideas.")
        member = await session.get(OrgMember, (payload.org_id, str(user_id)))
        if member is None or member.role not in {"OWNER", "ADMIN", "QUANT"}:
            raise HTTPException(status_code=403, detail="Insufficient org role.")
    if payload.project_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to link projects.")
        await require_project_role(session, payload.project_id, str(user_id), write=True)

    idea = ResearchIdea(
        id=str(uuid.uuid4()),
        org_id=payload.org_id,
        owner_id=str(user_id) if user_id else None,
        project_id=payload.project_id,
        title=payload.title.strip(),
        hypothesis=payload.hypothesis.strip(),
        asset_class=payload.asset_class,
        stage=payload.stage,
        priority=payload.priority,
        scorecard_verdict=payload.scorecard_verdict,
        notes=payload.notes,
    )
    session.add(idea)
    await session.commit()
    await session.refresh(idea)
    return await _idea_view(session, idea)


@router.patch("/api/pipeline/ideas/{idea_id}", dependencies=[Depends(require_api_auth)])
async def update_pipeline_idea(
    idea_id: str,
    payload: IdeaPatchRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    idea = await _authorize_idea(session, idea_id, user_id, write=True)
    for field, val in payload.model_dump(exclude_unset=True).items():
        if field == "title" and isinstance(val, str):
            clean = val.strip()
            if not clean:
                raise HTTPException(status_code=422, detail="Idea title cannot be blank.")
            val = clean
        setattr(idea, field, val)
    idea.updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(idea)
    return await _idea_view(session, idea)


@router.delete("/api/pipeline/ideas/{idea_id}", dependencies=[Depends(require_api_auth)])
async def delete_pipeline_idea(
    idea_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, bool]:
    user_id = getattr(request.state, "user_id", None)
    idea = await _authorize_idea(session, idea_id, user_id, write=True)
    await session.delete(idea)
    await session.commit()
    return {"deleted": True}


@router.post(
    "/api/pipeline/ideas/{idea_id}/spawn",
    status_code=201,
    dependencies=[Depends(require_api_auth)],
)
async def spawn_project_and_notebook(
    idea_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    """One-click convert a ResearchIdea into a Project + starter strategy + ResearchNotebook."""
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(
            status_code=401, detail="Sign in to spawn a project workspace from a research idea."
        )
    idea = await _authorize_idea(session, idea_id, str(user_id), write=True)

    project: Project | None = None
    if idea.project_id:
        project = await session.get(Project, idea.project_id)

    if project is None:
        project = Project(
            id=str(uuid.uuid4()),
            org_id=idea.org_id,
            owner_id=str(user_id),
            name=idea.title[:120],
            description=idea.hypothesis[:4000],
            market_preset=idea.asset_class,
            language="python",
        )
        session.add(project)
        session.add(
            ProjectFile(
                id=str(uuid.uuid4()),
                project_id=project.id,
                path="strategy.py",
                content=_starter_strategy_source(idea),
            )
        )
        idea.project_id = project.id

    notebook: ResearchNotebook | None = None
    if idea.linked_notebook_id:
        notebook = await session.get(ResearchNotebook, idea.linked_notebook_id)

    if notebook is None:
        symbol = _SYMBOL_BY_ASSET.get(idea.asset_class, "BTCUSDT")
        cells = [
            {
                "id": "cell-hypothesis",
                "cell_type": "markdown",
                "source": (
                    f"# {idea.title}\n\n"
                    f"**Asset Class:** `{idea.asset_class}`  \n"
                    f"**Hypothesis:** {idea.hypothesis or 'Exploratory alpha signal evaluation.'}"
                ),
                "outputs": [],
                "execution_count": None,
            },
            {
                **DEFAULT_NOTEBOOK_CELLS[1],
                "id": "cell-explore",
                "source": (
                    f'df = ql_data.ohlcv("{symbol}", timeframe="1h", source="auto", limit=120)\n'
                    'df["ret"] = df["close"].pct_change()\n'
                    'ql_chart.line(df.dropna(), title=f"Exploratory Series: '
                    + symbol
                    + '", y_cols=["close"])\n'
                    "df.tail(8)"
                ),
            },
        ]
        notebook = ResearchNotebook(
            id=str(uuid.uuid4()),
            project_id=project.id,
            title=f"{idea.title[:120]} — Research",
            cells_json=cells,
        )
        session.add(notebook)
        idea.linked_notebook_id = notebook.id

    if idea.stage == "IDEATION":
        idea.stage = "RESEARCH"
    idea.updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(idea)
    return {
        "idea": await _idea_view(session, idea),
        "project_id": project.id,
        "notebook_id": notebook.id,
    }

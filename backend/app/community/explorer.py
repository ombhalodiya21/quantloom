"""Strategy Explorer public showcase gallery, sanitized publish, vote, and 1-click clone."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.models import User
from ..accounts.router import db_session, require_user
from ..backtest.sandbox import StrategyValidationError, validate_strategy_ast
from ..education.samples import SAMPLE_ALGORITHMS
from ..projects.models import BacktestRun, Project, ProjectFile, PublicStrategy
from .sanitizer import sanitize_markdown_text

router = APIRouter(tags=["community-strategies"])
DbSession = Annotated[AsyncSession, Depends(db_session)]
UserId = Annotated[str, Depends(require_user)]

ALLOWED_METRICS = (
    "sharpe_ratio",
    "cagr_pct",
    "max_drawdown_pct",
    "total_return_pct",
    "win_rate_pct",
    "profit_factor",
    "verdict",
)


class PublishStrategyRequest(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    summary: str = Field(default="", max_length=2000)
    market_preset: Literal["CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"] = "CRYPTO"
    symbol: str = Field(default="BTCUSDT", min_length=1, max_length=32)
    timeframe: Literal["1m", "5m", "15m", "1h", "1d"] = "1h"
    code: str = Field(min_length=10, max_length=65000)
    backtest_run_id: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    sparkline: list[float] = Field(default_factory=list)
    verdict: Literal["PAPER-READY", "REJECTED"] | None = None


class VoteRequest(BaseModel):
    action: Literal["upvote", "bookmark"] = "upvote"


async def _ensure_starter_strategies(session: AsyncSession) -> None:
    existing = await session.scalar(select(PublicStrategy.id).limit(1))
    if existing is not None:
        return
    seeds = [
        (
            SAMPLE_ALGORITHMS[0],
            {
                "sharpe_ratio": 1.62,
                "cagr_pct": 24.4,
                "max_drawdown_pct": 8.2,
                "verdict": "PAPER-READY",
            },
            [100.0, 102.4, 101.8, 105.6, 109.2, 114.8, 118.4, 124.4],
            14,
            9,
        ),
        (
            SAMPLE_ALGORITHMS[7],
            {
                "sharpe_ratio": 1.38,
                "cagr_pct": 19.1,
                "max_drawdown_pct": 6.5,
                "verdict": "PAPER-READY",
            },
            [100.0, 101.1, 103.8, 102.9, 106.4, 111.0, 115.2, 119.1],
            11,
            7,
        ),
        (
            SAMPLE_ALGORITHMS[14],
            {
                "sharpe_ratio": 1.49,
                "cagr_pct": 16.8,
                "max_drawdown_pct": 5.4,
                "verdict": "PAPER-READY",
            },
            [100.0, 101.5, 102.8, 105.1, 108.6, 110.4, 113.9, 116.8],
            9,
            6,
        ),
    ]
    for sample, metrics, spark, upv, bmk in seeds:
        session.add(
            PublicStrategy(
                id=str(uuid.uuid4()),
                author_id=None,
                author_name="QuantLoom Desk",
                title=sample["title"],
                summary=sample["summary"],
                market_preset=sample["market"],
                symbol=sample["default_symbol"],
                timeframe=sample["timeframe"],
                code=sample["code"],
                metrics_json=metrics,
                sparkline_json=spark,
                upvotes=upv,
                bookmarks=bmk,
            )
        )
    await session.commit()


def _strategy_view(row: PublicStrategy, *, include_code: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": row.id,
        "author_id": row.author_id,
        "author_name": row.author_name,
        "title": row.title,
        "summary": row.summary,
        "market_preset": row.market_preset,
        "symbol": row.symbol,
        "timeframe": row.timeframe,
        "metrics": row.metrics_json or {},
        "sparkline": row.sparkline_json or [],
        "upvotes": row.upvotes,
        "bookmarks": row.bookmarks,
        "created_at": row.created_at.isoformat(),
    }
    if include_code:
        out["code"] = row.code
    return out


def _sanitize_metrics(
    raw_metrics: dict[str, Any], verdict: str | None
) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key in ALLOWED_METRICS:
        val = raw_metrics.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            clean[key] = round(float(val), 4)
        elif key == "verdict" and isinstance(val, str) and val in {"PAPER-READY", "REJECTED"}:
            clean[key] = val
    if verdict in {"PAPER-READY", "REJECTED"}:
        clean["verdict"] = verdict
    return clean


def _sample_sparkline(raw_curve: list[Any]) -> list[float]:
    if not raw_curve:
        return [100.0, 100.0]
    if isinstance(raw_curve[0], (int, float)):
        pts = [round(float(x), 3) for x in raw_curve[:40]]
        return pts
    vals = [float(pt.get("value", 100.0)) for pt in raw_curve if isinstance(pt, dict)]
    if not vals:
        return [100.0, 100.0]
    base = vals[0] if vals[0] > 0 else 100.0
    step = max(1, len(vals) // 24)
    sampled = [round((vals[i] / base) * 100.0, 2) for i in range(0, len(vals), step)]
    if round((vals[-1] / base) * 100.0, 2) != sampled[-1]:
        sampled.append(round((vals[-1] / base) * 100.0, 2))
    return sampled


@router.get("/api/community/strategies")
async def list_public_strategies(
    session: DbSession,
    market: Annotated[Literal["CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"] | None, Query()] = None,
    search: str | None = Query(default=None),
    sort_by: Literal["upvotes", "recent", "sharpe"] = Query(default="upvotes"),
) -> list[dict[str, Any]]:
    await _ensure_starter_strategies(session)
    stmt = select(PublicStrategy).order_by(
        desc(PublicStrategy.upvotes) if sort_by == "upvotes" else desc(PublicStrategy.created_at)
    )
    if market:
        stmt = stmt.where(PublicStrategy.market_preset == market)
    rows = (await session.scalars(stmt)).all()
    if search:
        needle = search.strip().lower()
        rows = [
            r
            for r in rows
            if needle in r.title.lower()
            or needle in r.summary.lower()
            or needle in r.symbol.lower()
        ]
    if sort_by == "sharpe":
        rows = sorted(
            rows,
            key=lambda r: float((r.metrics_json or {}).get("sharpe_ratio") or -999.0),
            reverse=True,
        )
    return [_strategy_view(r, include_code=False) for r in rows]


@router.get("/api/community/strategies/{strategy_id}")
async def get_public_strategy(strategy_id: str, session: DbSession) -> dict[str, Any]:
    await _ensure_starter_strategies(session)
    row = await session.get(PublicStrategy, strategy_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Published strategy not found.")
    return _strategy_view(row, include_code=True)


@router.post("/api/community/strategies", status_code=201)
async def publish_public_strategy(
    payload: PublishStrategyRequest,
    user_id: UserId,
    session: DbSession,
) -> dict[str, Any]:
    try:
        validate_strategy_ast(payload.code)
    except StrategyValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    user = await session.get(User, user_id)
    author_name = (user.full_name or user.email.split("@")[0]) if user else "QuantLoom Member"

    metrics_src = dict(payload.metrics)
    spark_src: list[Any] = list(payload.sparkline)
    if payload.backtest_run_id:
        run = await session.get(BacktestRun, payload.backtest_run_id)
        if run is not None and (run.user_id is None or run.user_id == user_id):
            metrics_src = {**dict(run.metrics_json or {}), **metrics_src}
            if not spark_src and run.equity_curve_json:
                spark_src = list(run.equity_curve_json)

    clean_title = sanitize_markdown_text(payload.title)[:160]
    if not clean_title:
        raise HTTPException(status_code=422, detail="Title cannot be empty.")

    row = PublicStrategy(
        id=str(uuid.uuid4()),
        author_id=user_id,
        author_name=sanitize_markdown_text(author_name)[:120] or "QuantLoom Member",
        title=clean_title,
        summary=sanitize_markdown_text(payload.summary)[:2000],
        market_preset=payload.market_preset,
        symbol=payload.symbol.strip().upper(),
        timeframe=payload.timeframe,
        code=payload.code,
        metrics_json=_sanitize_metrics(metrics_src, payload.verdict),
        sparkline_json=_sample_sparkline(spark_src),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _strategy_view(row, include_code=True)


@router.post("/api/community/strategies/{strategy_id}/vote")
async def vote_public_strategy(
    strategy_id: str,
    payload: VoteRequest,
    session: DbSession,
    request: Request,
) -> dict[str, Any]:
    _ = request
    row = await session.get(PublicStrategy, strategy_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Published strategy not found.")
    if payload.action == "bookmark":
        row.bookmarks += 1
    else:
        row.upvotes += 1
    await session.commit()
    await session.refresh(row)
    return {"id": row.id, "upvotes": row.upvotes, "bookmarks": row.bookmarks}


@router.post("/api/community/strategies/{strategy_id}/clone", status_code=201)
async def clone_public_strategy(
    strategy_id: str,
    user_id: UserId,
    session: DbSession,
) -> dict[str, Any]:
    row = await session.get(PublicStrategy, strategy_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Published strategy not found.")

    project = Project(
        id=str(uuid.uuid4()),
        org_id=None,
        owner_id=user_id,
        name=f"{row.title[:105]} (Clone)",
        description=row.summary,
        market_preset=row.market_preset,
        language="python",
    )
    session.add(project)
    session.add(
        ProjectFile(
            id=str(uuid.uuid4()),
            project_id=project.id,
            path="strategy.py",
            content=row.code,
        )
    )
    await session.commit()
    return {"project_id": project.id, "strategy_id": row.id, "name": project.name}

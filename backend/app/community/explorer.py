"""Strategy Explorer, DSR Leaderboard, Star Ratings (deduplicated), and 1-Click Clone."""

from __future__ import annotations

import json
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.models import User
from ..accounts.router import db_session, require_user
from ..backtest.sandbox import StrategyValidationError, validate_strategy_ast
from ..education.samples import SAMPLE_ALGORITHMS
from ..execution.reconciler import to_decimal
from ..projects.models import (
    BacktestRun,
    Project,
    ProjectFile,
    PublicStrategy,
    StrategyRating,
)
from .sanitizer import sanitize_markdown_text

router = APIRouter(tags=["community-strategies"])
DbSession = Annotated[AsyncSession, Depends(db_session)]
UserId = Annotated[str, Depends(require_user)]

ALLOWED_METRICS = (
    "sharpe_ratio",
    "dsr_score",
    "cagr_pct",
    "max_drawdown_pct",
    "total_return_pct",
    "win_rate_pct",
    "profit_factor",
    "trade_count",
    "verdict",
)


class PublishStrategyRequest(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    summary: str = Field(default="", max_length=2000)
    market_preset: Literal["CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"] = "CRYPTO"
    symbol: str = Field(default="BTCUSDT", min_length=1, max_length=32)
    timeframe: Literal["1m", "5m", "15m", "1h", "1d"] = "1h"
    code: str = Field(min_length=10, max_length=65000)
    project_id: str | None = None
    backtest_run_id: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    sparkline: list[float] = Field(default_factory=list)
    verdict: Literal["PAPER-READY", "REJECTED"] | None = None


class VoteRequest(BaseModel):
    action: Literal["upvote", "bookmark"] = "upvote"


class RateStrategyRequest(BaseModel):
    stars: int = Field(ge=1, le=5)
    review: str = Field(default="", max_length=1000)


def _dec_num(raw: Any, places: str = "0.0001") -> float:
    d = to_decimal(raw, default=Decimal("0"))
    return json.loads(str(d.quantize(Decimal(places), rounding=ROUND_HALF_UP)))  # type: ignore[no-any-return]


async def _ensure_starter_strategies(session: AsyncSession) -> None:
    existing = await session.scalar(select(PublicStrategy.id).limit(1))
    if existing is not None:
        return
    seeds: list[
        tuple[dict[str, Any], dict[str, Any], list[float], int, int, float, int, int]
    ] = [
        (
            SAMPLE_ALGORITHMS[0],
            {
                "sharpe_ratio": 1.62,
                "dsr_score": 0.94,
                "cagr_pct": 24.4,
                "max_drawdown_pct": 8.2,
                "trade_count": 64,
                "verdict": "PAPER-READY",
            },
            [100.0, 102.4, 101.8, 105.6, 109.2, 114.8, 118.4, 124.4],
            14,
            9,
            4.8,
            12,
            27,
        ),
        (
            SAMPLE_ALGORITHMS[7],
            {
                "sharpe_ratio": 1.38,
                "dsr_score": 0.89,
                "cagr_pct": 19.1,
                "max_drawdown_pct": 6.5,
                "trade_count": 48,
                "verdict": "PAPER-READY",
            },
            [100.0, 101.1, 103.8, 102.9, 106.4, 111.0, 115.2, 119.1],
            11,
            7,
            4.5,
            8,
            19,
        ),
        (
            SAMPLE_ALGORITHMS[14],
            {
                "sharpe_ratio": 1.49,
                "dsr_score": 0.91,
                "cagr_pct": 16.8,
                "max_drawdown_pct": 5.4,
                "trade_count": 42,
                "verdict": "PAPER-READY",
            },
            [100.0, 101.5, 102.8, 105.1, 108.6, 110.4, 113.9, 116.8],
            9,
            6,
            4.6,
            9,
            15,
        ),
    ]
    for sample, metrics, spark, upv, bmk, avg_r, r_cnt, c_cnt in seeds:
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
                sharpe=float(metrics["sharpe_ratio"]),
                dsr_score=float(metrics["dsr_score"]),
                cagr=float(metrics["cagr_pct"]),
                max_drawdown=float(metrics["max_drawdown_pct"]),
                trade_count=int(metrics["trade_count"]),
                four_gate_verdict=str(metrics["verdict"]),
                avg_rating=avg_r,
                rating_count=r_cnt,
                clone_count=c_cnt,
                metrics_json=metrics,
                sparkline_json=spark,
                upvotes=upv,
                bookmarks=bmk,
            )
        )
    await session.commit()


def _strategy_view(row: PublicStrategy, *, include_code: bool = True) -> dict[str, Any]:
    metrics = dict(row.metrics_json or {})
    sharpe = row.sharpe or float(metrics.get("sharpe_ratio") or 0.0)
    dsr = row.dsr_score or float(metrics.get("dsr_score") or 0.0)
    cagr = row.cagr or float(metrics.get("cagr_pct") or 0.0)
    max_dd = row.max_drawdown or float(metrics.get("max_drawdown_pct") or 0.0)
    trades = row.trade_count or int(metrics.get("trade_count") or 0)
    verdict = row.four_gate_verdict or str(metrics.get("verdict") or "PAPER-READY")

    out: dict[str, Any] = {
        "id": row.id,
        "author_id": row.author_id,
        "author_name": row.author_name,
        "project_id": row.project_id,
        "backtest_id": row.backtest_id,
        "title": row.title,
        "summary": row.summary,
        "market_preset": row.market_preset,
        "asset_class": row.market_preset,
        "symbol": row.symbol,
        "timeframe": row.timeframe,
        "sharpe": sharpe,
        "dsr_score": dsr,
        "cagr": cagr,
        "max_drawdown": max_dd,
        "trade_count": trades,
        "four_gate_verdict": verdict,
        "qualified_leaderboard": trades >= 30 and verdict == "PAPER-READY",
        "avg_rating": round(float(row.avg_rating or 0.0), 2),
        "rating_count": int(row.rating_count or 0),
        "clone_count": int(row.clone_count or 0),
        "metrics": metrics,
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
        if key == "trade_count" and isinstance(val, (int, float)) and not isinstance(val, bool):
            clean[key] = int(val)
        elif isinstance(val, (int, float)) and not isinstance(val, bool):
            clean[key] = _dec_num(val, "0.0001")
        elif key == "verdict" and isinstance(val, str) and val in {"PAPER-READY", "REJECTED"}:
            clean[key] = val
    if verdict in {"PAPER-READY", "REJECTED"}:
        clean["verdict"] = verdict
    return clean


def _sample_sparkline(raw_curve: list[Any]) -> list[float]:
    if not raw_curve:
        return [100.0, 100.0]
    if isinstance(raw_curve[0], (int, float)):
        return [_dec_num(x, "0.001") for x in raw_curve[:40]]
    vals = [
        to_decimal(pt.get("value"), default=Decimal("100"))
        for pt in raw_curve
        if isinstance(pt, dict)
    ]
    if not vals:
        return [100.0, 100.0]
    base = vals[0] if vals[0] > Decimal("0") else Decimal("100")
    step = max(1, len(vals) // 24)
    sampled = [
        _dec_num((vals[i] / base) * Decimal("100"), "0.01") for i in range(0, len(vals), step)
    ]
    last_val = _dec_num((vals[-1] / base) * Decimal("100"), "0.01")
    if last_val != sampled[-1]:
        sampled.append(last_val)
    return sampled


@router.get("/api/community/strategies")
async def list_public_strategies(
    session: DbSession,
    market: Annotated[Literal["CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"] | None, Query()] = None,
    search: str | None = Query(default=None),
    sort_by: Literal["upvotes", "recent", "sharpe", "dsr", "rating", "clones"] = Query(
        default="upvotes"
    ),
) -> list[dict[str, Any]]:
    await _ensure_starter_strategies(session)
    stmt = select(PublicStrategy).order_by(
        desc(PublicStrategy.upvotes) if sort_by == "upvotes" else desc(PublicStrategy.created_at)
    )
    if market:
        stmt = stmt.where(PublicStrategy.market_preset == market)
    rows = list((await session.scalars(stmt)).all())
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
        rows.sort(
            key=lambda r: float(r.sharpe or (r.metrics_json or {}).get("sharpe_ratio") or -999.0),
            reverse=True,
        )
    elif sort_by == "dsr":
        rows.sort(
            key=lambda r: float(r.dsr_score or (r.metrics_json or {}).get("dsr_score") or -999.0),
            reverse=True,
        )
    elif sort_by == "rating":
        rows.sort(
            key=lambda r: (float(r.avg_rating or 0.0), int(r.rating_count or 0)),
            reverse=True,
        )
    elif sort_by == "clones":
        rows.sort(key=lambda r: int(r.clone_count or 0), reverse=True)
    return [_strategy_view(r, include_code=False) for r in rows]


@router.get("/api/community/leaderboard")
async def get_strategy_leaderboard(
    session: DbSession,
    sort: Literal["dsr", "sharpe", "rating", "clones"] = Query(default="dsr"),
    asset_class: str = Query(default=""),
    min_trades: int = Query(default=0, ge=0, le=10000),
) -> list[dict[str, Any]]:
    await _ensure_starter_strategies(session)
    rows = list((await session.scalars(select(PublicStrategy))).all())
    ac = asset_class.strip().upper()
    if ac and ac != "ALL":
        rows = [r for r in rows if r.market_preset.upper() == ac]
    if min_trades > 0:
        rows = [r for r in rows if int(r.trade_count or 0) >= min_trades]

    def _sort_key(r: PublicStrategy) -> tuple[int, float]:
        is_qual = int(r.trade_count or 0) >= 30 and r.four_gate_verdict == "PAPER-READY"
        qualified = 1 if is_qual else 0
        if sort == "sharpe":
            return (qualified, float(r.sharpe or (r.metrics_json or {}).get("sharpe_ratio") or 0.0))
        if sort == "rating":
            return (qualified, float(r.avg_rating or 0.0))
        if sort == "clones":
            return (qualified, float(r.clone_count or 0))
        return (qualified, float(r.dsr_score or (r.metrics_json or {}).get("dsr_score") or 0.0))

    rows.sort(key=_sort_key, reverse=True)
    return [_strategy_view(r, include_code=False) for r in rows]


@router.get("/api/community/strategies/{strategy_id}")
async def get_public_strategy(strategy_id: str, session: DbSession) -> dict[str, Any]:
    await _ensure_starter_strategies(session)
    row = await session.get(PublicStrategy, strategy_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Published strategy not found.")
    ratings = list(
        (
            await session.scalars(
                select(StrategyRating)
                .where(StrategyRating.strategy_id == strategy_id)
                .order_by(desc(StrategyRating.updated_at))
                .limit(20)
            )
        ).all()
    )
    view = _strategy_view(row, include_code=True)
    view["reviews"] = [
        {
            "id": rt.id,
            "user_id": rt.user_id,
            "stars": rt.stars,
            "review": rt.review,
            "updated_at": rt.updated_at.isoformat(),
        }
        for rt in ratings
    ]
    return view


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
    dsr_val = _dec_num(metrics_src.get("dsr_score") or 0, "0.0001")
    trades_val = int(metrics_src.get("trade_count") or 0)
    if payload.backtest_run_id:
        run = await session.get(BacktestRun, payload.backtest_run_id)
        if run is not None and (run.user_id is None or run.user_id == user_id):
            metrics_src = {**dict(run.metrics_json or {}), **metrics_src}
            if run.dsr_score is not None:
                dsr_val = float(run.dsr_score)
            if not spark_src and run.equity_curve_json:
                spark_src = list(run.equity_curve_json)
            if run.trades_json and trades_val == 0:
                trades_val = len(run.trades_json)

    clean_title = sanitize_markdown_text(payload.title)[:160]
    if not clean_title:
        raise HTTPException(status_code=422, detail="Title cannot be empty.")

    sanitized_metrics = _sanitize_metrics(metrics_src, payload.verdict)
    verdict_val = str(sanitized_metrics.get("verdict") or payload.verdict or "PAPER-READY")

    row = PublicStrategy(
        id=str(uuid.uuid4()),
        author_id=user_id,
        author_name=sanitize_markdown_text(author_name)[:120] or "QuantLoom Member",
        project_id=payload.project_id,
        backtest_id=payload.backtest_run_id,
        title=clean_title,
        summary=sanitize_markdown_text(payload.summary)[:2000],
        market_preset=payload.market_preset,
        symbol=payload.symbol.strip().upper(),
        timeframe=payload.timeframe,
        code=payload.code,
        sharpe=float(sanitized_metrics.get("sharpe_ratio") or 0.0),
        dsr_score=dsr_val,
        cagr=float(sanitized_metrics.get("cagr_pct") or 0.0),
        max_drawdown=float(sanitized_metrics.get("max_drawdown_pct") or 0.0),
        trade_count=trades_val,
        four_gate_verdict=verdict_val,
        metrics_json={**sanitized_metrics, "dsr_score": dsr_val, "trade_count": trades_val},
        sparkline_json=_sample_sparkline(spark_src),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _strategy_view(row, include_code=True)


@router.post("/api/community/strategies/{strategy_id}/rate")
async def rate_public_strategy(
    strategy_id: str,
    payload: RateStrategyRequest,
    user_id: UserId,
    session: DbSession,
) -> dict[str, Any]:
    row = await session.get(PublicStrategy, strategy_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Published strategy not found.")

    clean_review = sanitize_markdown_text(payload.review)[:1000]
    existing = await session.scalar(
        select(StrategyRating).where(
            StrategyRating.user_id == user_id,
            StrategyRating.strategy_id == strategy_id,
        )
    )
    if existing is None:
        existing = StrategyRating(
            id=str(uuid.uuid4()),
            user_id=user_id,
            strategy_id=strategy_id,
            stars=payload.stars,
            review=clean_review,
        )
        session.add(existing)
    else:
        existing.stars = payload.stars
        existing.review = clean_review
    await session.flush()

    all_ratings = list(
        (
            await session.scalars(
                select(StrategyRating).where(StrategyRating.strategy_id == strategy_id)
            )
        ).all()
    )
    total_stars = sum(Decimal(r.stars) for r in all_ratings)
    count = len(all_ratings)
    avg = (
        _dec_num(total_stars / Decimal(count), "0.01")
        if count > 0
        else 0.0
    )
    row.avg_rating = float(avg)
    row.rating_count = count
    await session.commit()
    return {
        "strategy_id": strategy_id,
        "stars": payload.stars,
        "avg_rating": row.avg_rating,
        "rating_count": row.rating_count,
    }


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

    row.clone_count = int(row.clone_count or 0) + 1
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
    return {
        "project_id": project.id,
        "strategy_id": row.id,
        "name": project.name,
        "clone_count": row.clone_count,
    }

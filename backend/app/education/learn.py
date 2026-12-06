"""Structured QuantLoom Learning Hub courses and persistent user lesson progress."""

from __future__ import annotations

import contextlib
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.router import db_session, require_user
from ..projects.models import LearnProgress
from ..security import require_api_auth

router = APIRouter(tags=["learn"])
DbSession = Annotated[AsyncSession, Depends(db_session)]
UserId = Annotated[str, Depends(require_user)]

LEARNING_COURSES: list[dict[str, Any]] = [
    {
        "slug": "quantloom-101",
        "title": "QuantLoom 101: Zero-Lookahead Research",
        "level": "Foundations",
        "duration": "45 min",
        "summary": (
            "Master deterministic t -> t+1 order execution, exact Decimal ledger math, "
            "and QuantLoom's AST-sandboxed Strategy SDK."
        ),
        "lessons": [
            {
                "slug": "architecture-overview",
                "title": "1. Platform Architecture & AST Sandbox",
                "duration": "10 min",
                "sample_slug": "crypto-ema-cross",
                "doc_slug": "quickstart",
                "summary": (
                    "Understand how QuantLoom separates research notebooks, AST-validated "
                    "backtest workers, and encrypted live broker gateways."
                ),
                "takeaways": [
                    "Every strategy runs in an isolated worker blocking os/sys/socket imports.",
                    "Orders queued in on_bar(context, bar) fill on bar[t+1] open/mid/worst-case.",
                    "Financial cash, slippage, commission, and tax math uses Python Decimal.",
                ],
            },
            {
                "slug": "strategy-sdk-lifecycle",
                "title": "2. Writing Your First Zero-Lookahead Strategy",
                "duration": "12 min",
                "sample_slug": "crypto-vwap-reversion",
                "doc_slug": "strategy-api",
                "summary": (
                    "Implement initialize(context) and on_bar(context, bar) using bounded "
                    "context.history slices with zero future bar leakage."
                ),
                "takeaways": [
                    "Read past prices strictly via context.history[-lookback:].",
                    "Use context.positions.get(context.symbol, 0.0) before sizing new orders.",
                    "Emit structured telemetry via context.log(...) for tear sheet audit.",
                ],
            },
            {
                "slug": "notebook-to-strategy",
                "title": "3. From Exploratory Notebook (.ipynb) to Lab",
                "duration": "12 min",
                "sample_slug": "us-dual-momentum",
                "doc_slug": "backtesting-fees",
                "summary": (
                    "Prototyping alpha factors with ql_data.ohlcv() and ql_chart in Jupyter "
                    "cells before promoting signals into Strategy classes."
                ),
                "takeaways": [
                    "Pre-fetched OHLCV frames eliminate live network dependency inside cells.",
                    "Export/import standard nbformat v4 .ipynb files across quant teams.",
                    "Promote validated ideas cleanly via the Parallel Research Pipeline.",
                ],
            },
            {
                "slug": "slippage-tax-realism",
                "title": "4. Binance Fees & India April-2026 Statutory Taxes",
                "duration": "11 min",
                "sample_slug": "india-cnc-swing",
                "doc_slug": "backtesting-fees",
                "summary": (
                    "Account for bps slippage, exchange fees, and India NSE/F&O STT, stamp duty, "
                    "SEBI turnover charges, and 18% GST in Decimal precision."
                ),
                "takeaways": [
                    "Inspect statutory tax line-items in every HTML/PDF tear sheet.",
                    "Avoid hyper-frequent turnover that erodes edge under NFO_OPT / CNC STT.",
                    "Always compare pre-cost vs post-cost net profit in multi-run compare.",
                ],
            },
        ],
    },
    {
        "slug": "anti-overfitting",
        "title": "Eliminating Overfitting with WFO & Monte Carlo",
        "level": "Intermediate",
        "duration": "55 min",
        "summary": (
            "Validate strategies through QuantLoom's 4-Gate AI Strategist framework, "
            "anchored Walk-Forward Optimization, and parameter sensitivity heatmaps."
        ),
        "lessons": [
            {
                "slug": "four-gate-scorecard",
                "title": "1. The 4-Gate Validation Protocol",
                "duration": "15 min",
                "sample_slug": "crypto-vol-target-momentum",
                "doc_slug": "validation-optimization",
                "summary": (
                    "Why raw in-sample Sharpe fails out-of-sample and how QuantLoom gates "
                    "approve strategies as PAPER-READY or REJECTED."
                ),
                "takeaways": [
                    "Require positive out-of-sample Sharpe and controlled drawdown stability.",
                    "Penalize fragile single-spike parameters that collapse under perturbation.",
                    "Record gate verdicts directly onto Research Pipeline cards.",
                ],
            },
            {
                "slug": "parameter-sweeps-heatmaps",
                "title": "2. Grid vs Seeded Random Parameter Sweeps",
                "duration": "14 min",
                "sample_slug": "us-keltner-trend",
                "doc_slug": "validation-optimization",
                "summary": (
                    "Spot flat performance plateaus vs overfit needle spikes using 2D parameter "
                    "heatmaps inside /projects/[id]/optimize."
                ),
                "takeaways": [
                    "Prefer broad emerald clusters over isolated outlier cells.",
                    "Use seeded RANDOM sweeps when high-dimensional grids exceed 200 trials.",
                    "Apply robust plateau parameters cleanly with 1 click.",
                ],
            },
            {
                "slug": "walk-forward-anchoring",
                "title": "3. Rolling & Anchored Walk-Forward Windows",
                "duration": "14 min",
                "sample_slug": "crypto-donchian-breakout",
                "doc_slug": "validation-optimization",
                "summary": (
                    "Measure degradation between training folds and unseen forward test segments."
                ),
                "takeaways": [
                    "Compare normalized Base-100 equity curves across parameter regimes.",
                    "Inspect drawdown depth duration, not just peak-to-trough percentage.",
                    "Archive hypotheses quickly when out-of-sample expectancy drops.",
                ],
            },
            {
                "slug": "monte-carlo-stress",
                "title": "4. Trade-Order Bootstrapping & Tail Risk",
                "duration": "12 min",
                "sample_slug": "us-vol-parity-sizer",
                "doc_slug": "validation-optimization",
                "summary": (
                    "Model worst-case consecutive losing streaks and slippage shocks before "
                    "allocating paper or live capital."
                ),
                "takeaways": [
                    "Stress-test 2x slippage bps before trusting high-turnover strategies.",
                    "Scale position sizing inversely with realized rolling volatility.",
                    "Monitor reconciliation drift continuously during paper trading.",
                ],
            },
        ],
    },
    {
        "slug": "production-crypto-india",
        "title": "Production Crypto & SEBI-Compliant Indian Algos",
        "level": "Production",
        "duration": "60 min",
        "summary": (
            "Deploy resilient live execution using Binance 2026 WS API v3 User Data Streams "
            "and Kotak Neo SEBI April-2026 guardrails (Static IPv4, MPP, Freeze-Qty Slicing)."
        ),
        "lessons": [
            {
                "slug": "binance-ws-api-2026",
                "title": "1. Binance 2026 WS API v3 User Data Stream",
                "duration": "15 min",
                "sample_slug": "crypto-atr-breakout",
                "doc_slug": "binance-live",
                "summary": (
                    "Replacing retired REST listenKey workflows with signed "
                    "userDataStream.subscribe.signature over WebSocket API v3."
                ),
                "takeaways": [
                    "Connect via wss://ws-api.binance.com:443/ws-api/v3 (or Testnet).",
                    "Quantize stepSize and tickSize strictly via Decimal ROUND_DOWN.",
                    "Resolve ambiguous network timeouts via deterministic clientOrderId lookups.",
                ],
            },
            {
                "slug": "sebi-april-2026-india",
                "title": "2. Kotak Neo SEBI April 2026 Guardrails",
                "duration": "18 min",
                "sample_slug": "india-supertrend",
                "doc_slug": "kotak-neo-sebi",
                "summary": (
                    "Enforcing Static IPv4 binding, daily IST TOTP + MPIN authentication, "
                    "Algo ID tagging, and Market Price Protection (MPP)."
                ),
                "takeaways": [
                    "Server outbound IPv4 must match broker whitelist (StaticIpMismatchError).",
                    "Convert MARKET requests to protected limit collars when mpp_pct > 0.",
                    "Keep order throughput below exchange OPS thresholds (< 10 orders/sec).",
                ],
            },
            {
                "slug": "freeze-qty-scrip-master",
                "title": "3. NSE F&O Freeze-Qty Slicing & Scrip Master",
                "duration": "14 min",
                "sample_slug": "india-orb-15m",
                "doc_slug": "kotak-neo-sebi",
                "summary": (
                    "Automatic multi-leg lot slicing (`slice_order_by_freeze_qty`) aligned "
                    "with daily Kotak Neo Scrip Master contracts and NSE holidays."
                ),
                "takeaways": [
                    "Validate lot multiples and floor remainders cleanly in Decimal.",
                    "Split oversized NFO contracts automatically across freeze_qty chunks.",
                    "Always verify IST market sessions and holiday calendar before routing.",
                ],
            },
            {
                "slug": "kill-switch-vault-ops",
                "title": "4. Emergency Kill Switch, MultiFernet Vault & Step-Up",
                "duration": "13 min",
                "sample_slug": "india-nifty-momentum",
                "doc_slug": "self-hosting",
                "summary": (
                    "Operating MultiFernet encrypted broker vaults, human step-up confirmation, "
                    "execution reconciler drift auto-pause, and self-hosted Docker/ARM64."
                ),
                "takeaways": [
                    "AI workflows never place live capital orders without human step-up auth.",
                    "All API keys stay encrypted via MultiFernet with SecretScrubberFilter logs.",
                    "Engage the global Kill Switch immediately on execution drift.",
                ],
            },
        ],
    },
]

_VALID_LESSONS: set[tuple[str, str]] = {
    (course["slug"], lesson["slug"])
    for course in LEARNING_COURSES
    for lesson in course["lessons"]
}


class ProgressToggleRequest(BaseModel):
    course_slug: str = Field(min_length=1, max_length=80)
    lesson_slug: str = Field(min_length=1, max_length=80)
    completed: bool = True


@router.get("/api/learn/courses")
async def list_learning_courses(
    request: Request,
    session: DbSession,
) -> list[dict[str, Any]]:
    with contextlib.suppress(HTTPException):
        await require_api_auth(request)
    user_id = getattr(request.state, "user_id", None)
    completed_pairs: set[tuple[str, str]] = set()
    if user_id:
        rows = (
            await session.scalars(
                select(LearnProgress).where(
                    LearnProgress.user_id == str(user_id),
                    LearnProgress.completed.is_(True),
                )
            )
        ).all()
        completed_pairs = {(row.course_slug, row.lesson_slug) for row in rows}

    enriched: list[dict[str, Any]] = []
    for course in LEARNING_COURSES:
        lessons_out = []
        done_count = 0
        for lesson in course["lessons"]:
            is_done = (course["slug"], lesson["slug"]) in completed_pairs
            if is_done:
                done_count += 1
            lessons_out.append({**lesson, "completed": is_done})
        enriched.append(
            {
                **course,
                "lessons": lessons_out,
                "completed_count": done_count,
                "total_count": len(lessons_out),
            }
        )
    return enriched


@router.get("/api/learn/progress")
async def get_learn_progress(user_id: UserId, session: DbSession) -> dict[str, Any]:
    rows = (
        await session.scalars(
            select(LearnProgress).where(
                LearnProgress.user_id == user_id,
                LearnProgress.completed.is_(True),
            )
        )
    ).all()
    items = [
        {
            "course_slug": row.course_slug,
            "lesson_slug": row.lesson_slug,
            "completed_at": row.completed_at.isoformat(),
        }
        for row in rows
    ]
    return {"completed": items, "total_completed": len(items)}


@router.post("/api/learn/progress")
async def save_learn_progress(
    payload: ProgressToggleRequest,
    user_id: UserId,
    session: DbSession,
) -> dict[str, Any]:
    if (payload.course_slug, payload.lesson_slug) not in _VALID_LESSONS:
        raise HTTPException(status_code=404, detail="Course or lesson not found.")

    existing = await session.scalar(
        select(LearnProgress).where(
            LearnProgress.user_id == user_id,
            LearnProgress.course_slug == payload.course_slug,
            LearnProgress.lesson_slug == payload.lesson_slug,
        )
    )
    now = datetime.now(UTC)
    if existing is None:
        existing = LearnProgress(
            id=str(uuid.uuid4()),
            user_id=user_id,
            course_slug=payload.course_slug,
            lesson_slug=payload.lesson_slug,
            completed=payload.completed,
            completed_at=now,
        )
        session.add(existing)
    else:
        existing.completed = payload.completed
        existing.completed_at = now
    await session.commit()
    return {
        "course_slug": payload.course_slug,
        "lesson_slug": payload.lesson_slug,
        "completed": payload.completed,
    }

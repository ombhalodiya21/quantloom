"""Community Q&A Forum and Shared Research Feed with XSS sanitization & ownership guards."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.dependencies import has_global_admin_role
from ..accounts.models import User
from ..accounts.router import db_session, require_user
from ..projects.models import (
    BacktestRun,
    ForumPost,
    ForumReply,
    ResearchComment,
    ResearchPost,
)
from .sanitizer import sanitize_markdown_text

router = APIRouter(tags=["community-forum"])
DbSession = Annotated[AsyncSession, Depends(db_session)]
UserId = Annotated[str, Depends(require_user)]

ALLOWED_SNAPSHOT_KEYS = ("sharpe_ratio", "cagr_pct", "max_drawdown_pct", "total_return_pct")


class ForumPostCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=12000)
    tags: list[str] = Field(default_factory=list, max_length=6)


class ForumReplyCreateRequest(BaseModel):
    body: str = Field(min_length=2, max_length=8000)


class ResearchPostCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    summary: str = Field(default="", max_length=2000)
    body: str = Field(min_length=5, max_length=20000)
    tags: list[str] = Field(default_factory=list, max_length=6)
    linked_backtest_id: str | None = None
    linked_notebook_id: str | None = None


class ResearchCommentCreateRequest(BaseModel):
    body: str = Field(min_length=2, max_length=6000)


async def _ensure_starter_forum_and_research(session: AsyncSession) -> None:
    if await session.scalar(select(ForumPost.id).limit(1)) is None:
        seeds = [
            (
                "Migrating from REST listenKey to Binance 2026 WS API v3 streams",
                (
                    "QuantLoom's `BinanceUserDataStream` uses `userDataStream.subscribe.signature` "
                    "on `wss://ws-api.binance.com:443/ws-api/v3` so no REST `listenKey` refresh "
                    "is needed."
                ),
                ["binance", "strategies"],
                12,
                "Verified: use `BinanceLiveBroker.connect()` after saving encrypted keys.",
            ),
            (
                "Configuring SEBI April 2026 Static IPv4 + MPP + Freeze-Qty on Kotak Neo",
                (
                    "Ensure `whitelisted_static_ip` matches your server's public IPv4 and pass "
                    "`mpp_pct > 0` for market orders. Oversized NFO orders slice automatically via "
                    "`slice_order_by_freeze_qty()`."
                ),
                ["kotak-neo", "sebi-2026"],
                15,
                "Also complete daily IST TOTP + MPIN re-auth before 09:00 IST open.",
            ),
            (
                "Why t -> t+1 execution matters in backtesting mean reversion systems",
                (
                    "Filling signals on bar `t` introduces same-bar lookahead. QuantLoom queues "
                    "orders during `on_bar(context, bar)` and executes cleanly on bar `t+1`."
                ),
                ["backtesting", "strategies"],
                9,
                "Check `worst_case` tie-breaker + realistic `slippage_bps` before promotion.",
            ),
            (
                "Preventing false discovery with Bailey & Lopez de Prado Deflated Sharpe (DSR)",
                (
                    "Running 50 parameter sweeps inflates in-sample Sharpe. Compute `DSR` and PBO "
                    "in `/projects/[id]/optimize` before trusting high-Sharpe backtests."
                ),
                ["dsr-overfitting", "backtesting"],
                14,
                "Require DSR >= 0.85, PBO < 0.25, and at least 30 out-of-sample trades.",
            ),
        ]
        for title, body, tags, upv, answer in seeds:
            pid = str(uuid.uuid4())
            session.add(
                ForumPost(
                    id=pid,
                    author_id=None,
                    author_name="QuantLoom Maintainer",
                    title=title,
                    body=body,
                    tags_json=tags,
                    upvotes=upv,
                )
            )
            session.add(
                ForumReply(
                    id=str(uuid.uuid4()),
                    post_id=pid,
                    author_id=None,
                    author_name="QuantLoom Staff Engineer",
                    body=answer,
                    is_accepted_answer=True,
                    upvotes=upv - 2,
                )
            )

    if await session.scalar(select(ResearchPost.id).limit(1)) is None:
        session.add(
            ResearchPost(
                id=str(uuid.uuid4()),
                author_id=None,
                author_name="QuantLoom Research Desk",
                title="Impact of April 2026 India F&O STT Revision on Intraday Expectancy",
                summary=(
                    "Comparing NFO_FUT and NFO_OPT net expectancy pre- and post-April 2026 STT "
                    "using QuantLoom's pure Decimal india_charges module."
                ),
                body=(
                    "We swept 15m and 1h trend followers across `^NSEI` and observed that raising "
                    "turnover filters eliminates marginal trades eroded by 0.05% NFO_FUT and "
                    "0.15% option sell STT."
                ),
                tags_json=["kotak-neo", "sebi-2026", "backtesting"],
                snapshot_metrics_json={
                    "sharpe_ratio": 1.44,
                    "cagr_pct": 18.6,
                    "max_drawdown_pct": 6.1,
                },
                upvotes=18,
            )
        )
    await session.commit()


def _clean_tags(raw_tags: list[str]) -> list[str]:
    out: list[str] = []
    for tag in raw_tags[:6]:
        clean = sanitize_markdown_text(tag).lower().replace(" ", "-")[:32]
        if clean and clean not in out:
            out.append(clean)
    return out


async def _author_display_name(session: AsyncSession, user_id: str) -> str:
    user = await session.get(User, user_id)
    if user is None:
        return "QuantLoom Member"
    raw = user.full_name or user.email.split("@")[0]
    return sanitize_markdown_text(raw)[:120] or "QuantLoom Member"


@router.get("/api/community/forum")
async def list_forum_posts(
    session: DbSession,
    tag: str | None = Query(default=None),
    search: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    await _ensure_starter_forum_and_research(session)
    posts = (
        await session.scalars(select(ForumPost).order_by(desc(ForumPost.created_at)))
    ).all()
    if tag:
        needle_tag = tag.strip().lower()
        posts = [p for p in posts if needle_tag in [str(t).lower() for t in (p.tags_json or [])]]
    if search:
        needle = search.strip().lower()
        posts = [
            p
            for p in posts
            if needle in p.title.lower() or needle in p.body.lower()
        ]

    result: list[dict[str, Any]] = []
    for p in posts:
        replies = (
            await session.scalars(select(ForumReply).where(ForumReply.post_id == p.id))
        ).all()
        result.append(
            {
                "id": p.id,
                "author_id": p.author_id,
                "author_name": p.author_name,
                "title": p.title,
                "body": p.body,
                "tags": p.tags_json or [],
                "upvotes": p.upvotes,
                "reply_count": len(replies),
                "has_accepted_answer": any(r.is_accepted_answer for r in replies),
                "created_at": p.created_at.isoformat(),
            }
        )
    return result


@router.post("/api/community/forum", status_code=201)
async def create_forum_post(
    payload: ForumPostCreateRequest,
    user_id: UserId,
    session: DbSession,
) -> dict[str, Any]:
    title = sanitize_markdown_text(payload.title)[:200]
    body = sanitize_markdown_text(payload.body)[:12000]
    if not title or not body:
        raise HTTPException(status_code=422, detail="Title and body cannot be empty.")

    row = ForumPost(
        id=str(uuid.uuid4()),
        author_id=user_id,
        author_name=await _author_display_name(session, user_id),
        title=title,
        body=body,
        tags_json=_clean_tags(payload.tags),
        upvotes=0,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return {
        "id": row.id,
        "author_id": row.author_id,
        "author_name": row.author_name,
        "title": row.title,
        "body": row.body,
        "tags": row.tags_json or [],
        "upvotes": row.upvotes,
        "reply_count": 0,
        "has_accepted_answer": False,
        "created_at": row.created_at.isoformat(),
    }


@router.get("/api/community/forum/{post_id}")
async def get_forum_post_detail(post_id: str, session: DbSession) -> dict[str, Any]:
    post = await session.get(ForumPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Forum discussion not found.")
    replies = (
        await session.scalars(
            select(ForumReply)
            .where(ForumReply.post_id == post_id)
            .order_by(desc(ForumReply.is_accepted_answer), desc(ForumReply.upvotes))
        )
    ).all()
    return {
        "id": post.id,
        "author_id": post.author_id,
        "author_name": post.author_name,
        "title": post.title,
        "body": post.body,
        "tags": post.tags_json or [],
        "upvotes": post.upvotes,
        "created_at": post.created_at.isoformat(),
        "replies": [
            {
                "id": r.id,
                "post_id": r.post_id,
                "author_id": r.author_id,
                "author_name": r.author_name,
                "body": r.body,
                "is_accepted_answer": r.is_accepted_answer,
                "upvotes": r.upvotes,
                "created_at": r.created_at.isoformat(),
            }
            for r in replies
        ],
    }


@router.delete("/api/community/forum/{post_id}")
async def delete_forum_post(
    post_id: str,
    user_id: UserId,
    session: DbSession,
) -> dict[str, bool]:
    post = await session.get(ForumPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Forum discussion not found.")
    if post.author_id != user_id and not await has_global_admin_role(session, user_id):
        raise HTTPException(status_code=403, detail="Only the post author can delete this thread.")
    await session.delete(post)
    await session.commit()
    return {"deleted": True}


@router.post("/api/community/forum/{post_id}/replies", status_code=201)
async def add_forum_reply(
    post_id: str,
    payload: ForumReplyCreateRequest,
    user_id: UserId,
    session: DbSession,
) -> dict[str, Any]:
    post = await session.get(ForumPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Forum discussion not found.")
    body = sanitize_markdown_text(payload.body)[:8000]
    if not body:
        raise HTTPException(status_code=422, detail="Reply body cannot be empty.")

    reply = ForumReply(
        id=str(uuid.uuid4()),
        post_id=post_id,
        author_id=user_id,
        author_name=await _author_display_name(session, user_id),
        body=body,
        is_accepted_answer=False,
        upvotes=0,
    )
    post.updated_at = datetime.now(UTC)
    session.add(reply)
    await session.commit()
    await session.refresh(reply)
    return {
        "id": reply.id,
        "post_id": reply.post_id,
        "author_id": reply.author_id,
        "author_name": reply.author_name,
        "body": reply.body,
        "is_accepted_answer": reply.is_accepted_answer,
        "upvotes": reply.upvotes,
        "created_at": reply.created_at.isoformat(),
    }


@router.post("/api/community/forum/{post_id}/replies/{reply_id}/accept")
async def accept_forum_reply(
    post_id: str,
    reply_id: str,
    user_id: UserId,
    session: DbSession,
) -> dict[str, Any]:
    post = await session.get(ForumPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Forum discussion not found.")
    if post.author_id != user_id and not await has_global_admin_role(session, user_id):
        raise HTTPException(
            status_code=403, detail="Only the question author can mark an accepted answer."
        )
    target_reply = await session.get(ForumReply, reply_id)
    if target_reply is None or target_reply.post_id != post_id:
        raise HTTPException(status_code=404, detail="Reply not found.")

    siblings = (
        await session.scalars(select(ForumReply).where(ForumReply.post_id == post_id))
    ).all()
    for sibling in siblings:
        sibling.is_accepted_answer = sibling.id == reply_id
    await session.commit()
    return {"reply_id": reply_id, "is_accepted_answer": True}


@router.post("/api/community/forum/{post_id}/upvote")
async def upvote_forum_post(post_id: str, session: DbSession) -> dict[str, Any]:
    post = await session.get(ForumPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Forum discussion not found.")
    post.upvotes += 1
    await session.commit()
    return {"id": post.id, "upvotes": post.upvotes}


@router.post("/api/community/forum/{post_id}/replies/{reply_id}/upvote")
async def upvote_forum_reply(post_id: str, reply_id: str, session: DbSession) -> dict[str, Any]:
    reply = await session.get(ForumReply, reply_id)
    if reply is None or reply.post_id != post_id:
        raise HTTPException(status_code=404, detail="Reply not found.")
    reply.upvotes += 1
    await session.commit()
    return {"id": reply.id, "upvotes": reply.upvotes}


@router.get("/api/community/research")
async def list_research_posts(
    session: DbSession,
    tag: str | None = Query(default=None),
    search: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    await _ensure_starter_forum_and_research(session)
    rows = (
        await session.scalars(select(ResearchPost).order_by(desc(ResearchPost.created_at)))
    ).all()
    if tag:
        needle_tag = tag.strip().lower()
        rows = [r for r in rows if needle_tag in [str(t).lower() for t in (r.tags_json or [])]]
    if search:
        needle = search.strip().lower()
        rows = [
            r
            for r in rows
            if needle in r.title.lower()
            or needle in r.summary.lower()
            or needle in r.body.lower()
        ]
    out: list[dict[str, Any]] = []
    for r in rows:
        comments = (
            await session.scalars(
                select(ResearchComment)
                .where(ResearchComment.post_id == r.id)
                .order_by(ResearchComment.created_at.asc())
            )
        ).all()
        out.append(
            {
                "id": r.id,
                "author_id": r.author_id,
                "author_name": r.author_name,
                "title": r.title,
                "summary": r.summary,
                "body": r.body,
                "tags": r.tags_json or [],
                "linked_backtest_id": r.linked_backtest_id,
                "linked_notebook_id": r.linked_notebook_id,
                "snapshot_metrics": r.snapshot_metrics_json or {},
                "upvotes": r.upvotes,
                "comments": [
                    {
                        "id": c.id,
                        "author_name": c.author_name,
                        "body": c.body,
                        "created_at": c.created_at.isoformat(),
                    }
                    for c in comments
                ],
                "created_at": r.created_at.isoformat(),
            }
        )
    return out


@router.post("/api/community/research", status_code=201)
async def create_research_post(
    payload: ResearchPostCreateRequest,
    user_id: UserId,
    session: DbSession,
) -> dict[str, Any]:
    title = sanitize_markdown_text(payload.title)[:200]
    body = sanitize_markdown_text(payload.body)[:20000]
    if not title or not body:
        raise HTTPException(status_code=422, detail="Title and body cannot be empty.")

    snap_metrics: dict[str, Any] = {}
    if payload.linked_backtest_id:
        run = await session.get(BacktestRun, payload.linked_backtest_id)
        if run is not None and (run.user_id is None or run.user_id == user_id):
            raw_m = dict(run.metrics_json or {})
            snap_metrics = {k: raw_m[k] for k in ALLOWED_SNAPSHOT_KEYS if k in raw_m}

    row = ResearchPost(
        id=str(uuid.uuid4()),
        author_id=user_id,
        author_name=await _author_display_name(session, user_id),
        title=title,
        summary=sanitize_markdown_text(payload.summary)[:2000],
        body=body,
        tags_json=_clean_tags(payload.tags),
        linked_backtest_id=payload.linked_backtest_id,
        linked_notebook_id=payload.linked_notebook_id,
        snapshot_metrics_json=snap_metrics,
        upvotes=0,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return {
        "id": row.id,
        "author_id": row.author_id,
        "author_name": row.author_name,
        "title": row.title,
        "summary": row.summary,
        "body": row.body,
        "tags": row.tags_json or [],
        "linked_backtest_id": row.linked_backtest_id,
        "linked_notebook_id": row.linked_notebook_id,
        "snapshot_metrics": row.snapshot_metrics_json or {},
        "upvotes": row.upvotes,
        "comments": [],
        "created_at": row.created_at.isoformat(),
    }


@router.post("/api/community/research/{post_id}/comments", status_code=201)
async def add_research_comment(
    post_id: str,
    payload: ResearchCommentCreateRequest,
    user_id: UserId,
    session: DbSession,
) -> dict[str, Any]:
    post = await session.get(ResearchPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Research post not found.")
    body = sanitize_markdown_text(payload.body)[:6000]
    if not body:
        raise HTTPException(status_code=422, detail="Comment cannot be empty.")

    comment = ResearchComment(
        id=str(uuid.uuid4()),
        post_id=post_id,
        author_id=user_id,
        author_name=await _author_display_name(session, user_id),
        body=body,
    )
    session.add(comment)
    await session.commit()
    await session.refresh(comment)
    return {
        "id": comment.id,
        "author_name": comment.author_name,
        "body": comment.body,
        "created_at": comment.created_at.isoformat(),
    }


@router.post("/api/community/research/{post_id}/upvote")
async def upvote_research_post(post_id: str, session: DbSession) -> dict[str, Any]:
    post = await session.get(ResearchPost, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Research post not found.")
    post.upvotes += 1
    await session.commit()
    return {"id": post.id, "upvotes": post.upvotes}

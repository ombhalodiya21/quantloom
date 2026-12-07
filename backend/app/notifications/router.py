"""Notification Center & Multi-Channel Alert API (/api/notifications & /api/v1/notifications)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..risk.models import Notification, NotificationPreference
from ..security import require_api_auth
from .email import send_notification_email
from .inbox import clear_dev_inbox_messages, list_dev_inbox_messages
from .telegram import send_telegram_alert

router = APIRouter(tags=["notifications"])


async def db_session(request: Request):
    await request.app.state.ensure_paper_ready()
    async with request.app.state.paper_session_factory() as session:
        yield session


DbSession = Annotated[AsyncSession, Depends(db_session)]

DEFAULT_EVENT_TYPES = (
    "ORDER_FILL",
    "ORDER_REJECTED",
    "CRASH_AUTO_RESTART",
    "CRASH_LOOP_HALTED",
    "KOTAK_TOTP_EXPIRY",
    "RECONCILIATION_DRIFT",
    "FEED_STALENESS",
    "DAILY_LOSS_BREAKER",
    "KILL_SWITCH",
)


def _default_channel_matrix() -> dict[str, dict[str, bool]]:
    return {
        ev: {
            "in_app": True,
            "email": ev in {"CRASH_LOOP_HALTED", "KILL_SWITCH", "DAILY_LOSS_BREAKER"},
            "telegram": ev != "ORDER_FILL",
            "webhook": ev in {"CRASH_LOOP_HALTED", "KILL_SWITCH"},
            "sms": ev in {"CRASH_LOOP_HALTED", "KILL_SWITCH"},
        }
        for ev in DEFAULT_EVENT_TYPES
    }


class NotificationTestRequest(BaseModel):
    channel: str = Field(default="all", pattern="^(all|telegram|email|webhook|sms)$")
    event_type: str = Field(default="SYSTEM_TEST", min_length=1, max_length=64)
    message: str = Field(
        default="QuantLoom notification pipeline operational.",
        min_length=1,
        max_length=1000,
    )
    to_email: str = Field(default="local@quantloom.dev", max_length=254)


class NotificationPreferencesPayload(BaseModel):
    channels: dict[str, dict[str, bool]] = Field(default_factory=dict)
    quiet_hours_start: str | None = Field(default=None, max_length=8)
    quiet_hours_end: str | None = Field(default=None, max_length=8)
    timezone: str = Field(default="UTC", max_length=64)


@router.get("/api/v1/notifications/inbox")
async def get_notification_inbox(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """Inspect local dev-mock Telegram & Email notifications cleanly without external setup."""
    session_factory = getattr(request.app.state, "paper_session_factory", None)
    items = await list_dev_inbox_messages(limit=limit, session_factory=session_factory)
    return {
        "telegram_configured": bool(
            settings.telegram_bot_token.strip() and settings.telegram_chat_id.strip()
        ),
        "smtp_configured": bool(settings.smtp_host.strip()),
        "count": len(items),
        "items": items,
    }


@router.post("/api/v1/notifications/test")
async def send_test_notification_v1(
    request: Request,
    payload: NotificationTestRequest | None = None,
) -> dict[str, Any]:
    """Send a test Telegram alert and/or email through real services or the Dev Mock Inbox."""
    req = payload or NotificationTestRequest()
    session_factory = getattr(request.app.state, "paper_session_factory", None)
    deliveries: list[dict[str, Any]] = []

    if req.channel in {"all", "telegram"}:
        deliveries.append(
            await send_telegram_alert(
                event_type=req.event_type,
                message=req.message,
                severity="INFO",
                session_factory=session_factory,
            )
        )
    if req.channel in {"all", "email"}:
        deliveries.append(
            await send_notification_email(
                to_email=req.to_email,
                subject=f"[QuantLoom] {req.event_type}",
                plain_body=req.message,
                event_type=req.event_type,
                severity="INFO",
                session_factory=session_factory,
            )
        )

    return {
        "sent": any(bool(item.get("ok")) for item in deliveries),
        "deliveries": deliveries,
    }


@router.delete("/api/v1/notifications/inbox")
async def purge_notification_inbox(request: Request) -> dict[str, bool]:
    session_factory = getattr(request.app.state, "paper_session_factory", None)
    await clear_dev_inbox_messages(session_factory=session_factory)
    return {"cleared": True}


@router.get("/api/notifications", dependencies=[Depends(require_api_auth)])
async def list_notifications(
    request: Request,
    session: DbSession,
    category: str | None = Query(default=None, max_length=24),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    stmt = select(Notification).order_by(desc(Notification.created_at)).limit(limit)
    if user_id:
        stmt = stmt.where((Notification.user_id == str(user_id)) | Notification.user_id.is_(None))
    if category and category.strip():
        stmt = stmt.where(Notification.category == category.strip().upper())

    rows = list((await session.scalars(stmt)).all())
    unread_count = sum(1 for row in rows if row.read_at is None)
    return {
        "unread_count": unread_count,
        "items": [
            {
                "id": row.id,
                "category": row.category,
                "severity": row.severity,
                "title": row.title,
                "body": row.body,
                "action_url": row.action_url,
                "read_at": row.read_at.isoformat() if row.read_at else None,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ],
    }


@router.post("/api/notifications/{notification_id}/read", dependencies=[Depends(require_api_auth)])
async def mark_notification_read(
    notification_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    row = await session.get(Notification, notification_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found.")
    user_id = getattr(request.state, "user_id", None)
    if user_id and row.user_id is not None and row.user_id != str(user_id):
        raise HTTPException(status_code=404, detail="Notification not found.")
    row.read_at = datetime.now(UTC)
    await session.commit()
    return {"id": row.id, "read_at": row.read_at.isoformat()}


@router.post("/api/notifications/read-all", dependencies=[Depends(require_api_auth)])
async def mark_all_notifications_read(
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    user_id = getattr(request.state, "user_id", None)
    now = datetime.now(UTC)
    stmt = update(Notification).where(Notification.read_at.is_(None)).values(read_at=now)
    if user_id:
        stmt = stmt.where((Notification.user_id == str(user_id)) | Notification.user_id.is_(None))
    res = await session.execute(stmt)
    await session.commit()
    return {"marked_read": int(getattr(res, "rowcount", 0) or 0)}


@router.get("/api/notifications/preferences", dependencies=[Depends(require_api_auth)])
async def get_notification_preferences(
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    uid = str(getattr(request.state, "user_id", None) or "default")
    pref = await session.get(NotificationPreference, uid)
    defaults = _default_channel_matrix()
    if pref is None:
        return {
            "channels": defaults,
            "quiet_hours_start": None,
            "quiet_hours_end": None,
            "timezone": "UTC",
        }
    merged = {**defaults, **dict(pref.channels_json or {})}
    return {
        "channels": merged,
        "quiet_hours_start": pref.quiet_hours_start,
        "quiet_hours_end": pref.quiet_hours_end,
        "timezone": pref.timezone,
    }


@router.put("/api/notifications/preferences", dependencies=[Depends(require_api_auth)])
async def update_notification_preferences(
    payload: NotificationPreferencesPayload,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    uid = str(getattr(request.state, "user_id", None) or "default")
    pref = await session.get(NotificationPreference, uid)
    if pref is None:
        pref = NotificationPreference(user_id=uid, channels_json=_default_channel_matrix())
        session.add(pref)
    pref.channels_json = {**_default_channel_matrix(), **payload.channels}
    pref.quiet_hours_start = payload.quiet_hours_start
    pref.quiet_hours_end = payload.quiet_hours_end
    pref.timezone = payload.timezone
    await session.commit()
    return {
        "channels": pref.channels_json,
        "quiet_hours_start": pref.quiet_hours_start,
        "quiet_hours_end": pref.quiet_hours_end,
        "timezone": pref.timezone,
    }


@router.post("/api/notifications/test-alert", dependencies=[Depends(require_api_auth)])
async def trigger_test_notification_center_alert(
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    uid = getattr(request.state, "user_id", None)
    dispatcher = getattr(request.app.state, "notification_dispatcher", None)
    if dispatcher is not None:
        res = await dispatcher.dispatch_alert(
            event_type="SYSTEM_TEST",
            message="QuantLoom Multi-Channel Notification & In-App Alert Verification.",
            severity="INFO",
            bypass_limits=True,
            user_id=str(uid) if uid else None,
            category="SYSTEM",
            title="Notification Pipeline Verified",
            action_url="/settings/notifications",
        )
        return res
    note = Notification(
        id=str(uuid.uuid4()),
        user_id=str(uid) if uid else None,
        category="SYSTEM",
        severity="INFO",
        title="Notification Pipeline Verified",
        body="In-app notification center test alert created.",
        action_url="/settings/notifications",
    )
    session.add(note)
    await session.commit()
    return {"sent": True, "in_app_saved": True, "deliveries": []}

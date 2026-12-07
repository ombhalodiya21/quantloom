"""Notifications API router (/api/v1/notifications/inbox and /test) with dev mock fallback."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from ..config import settings
from .email import send_notification_email
from .inbox import clear_dev_inbox_messages, list_dev_inbox_messages
from .telegram import send_telegram_alert

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


class NotificationTestRequest(BaseModel):
    channel: str = Field(default="all", pattern="^(all|telegram|email)$")
    event_type: str = Field(default="SYSTEM_TEST", min_length=1, max_length=64)
    message: str = Field(
        default="QuantLoom notification pipeline operational.",
        min_length=1,
        max_length=1000,
    )
    to_email: str = Field(default="local@quantloom.dev", max_length=254)


@router.get("/inbox")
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


@router.post("/test")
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


@router.delete("/inbox")
async def purge_notification_inbox(request: Request) -> dict[str, bool]:
    session_factory = getattr(request.app.state, "paper_session_factory", None)
    await clear_dev_inbox_messages(session_factory=session_factory)
    return {"cleared": True}

"""Shared Dev Mock Alert Inbox (in-memory ring + optional SQLAlchemy persistence)."""

from __future__ import annotations

import uuid
from collections import deque
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..logging_security import scrub_secrets
from ..risk.models import DevNotificationInbox

_MEMORY_INBOX: deque[dict[str, Any]] = deque(maxlen=200)


async def record_dev_inbox_message(
    *,
    channel: str,
    event_type: str,
    severity: str,
    recipient: str = "",
    subject: str = "",
    body: str,
    delivered_live: bool = False,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> dict[str, Any]:
    """Store a scrubbed notification record in memory and DB (when available)."""
    entry_id = str(uuid.uuid4())
    now = datetime.now(UTC)
    clean_body = scrub_secrets(body)
    clean_subject = scrub_secrets(subject)
    clean_recipient = scrub_secrets(recipient)
    entry: dict[str, Any] = {
        "id": entry_id,
        "channel": channel,
        "event_type": event_type,
        "severity": severity,
        "recipient": clean_recipient,
        "subject": clean_subject,
        "body": clean_body,
        "delivered_live": bool(delivered_live),
        "created_at": now.isoformat(),
    }
    _MEMORY_INBOX.appendleft(entry)

    if session_factory is not None:
        try:
            async with session_factory() as session:
                session.add(
                    DevNotificationInbox(
                        id=entry_id,
                        channel=channel,
                        event_type=event_type,
                        severity=severity,
                        recipient=clean_recipient,
                        subject=clean_subject,
                        body=clean_body,
                        delivered_live=bool(delivered_live),
                        created_at=now,
                    )
                )
                await session.commit()
        except Exception:
            pass
    return entry


async def list_dev_inbox_messages(
    *,
    limit: int = 50,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> list[dict[str, Any]]:
    if session_factory is not None:
        try:
            async with session_factory() as session:
                rows = (
                    await session.scalars(
                        select(DevNotificationInbox)
                        .order_by(desc(DevNotificationInbox.created_at))
                        .limit(limit)
                    )
                ).all()
                if rows:
                    return [
                        {
                            "id": row.id,
                            "channel": row.channel,
                            "event_type": row.event_type,
                            "severity": row.severity,
                            "recipient": row.recipient,
                            "subject": row.subject,
                            "body": row.body,
                            "delivered_live": row.delivered_live,
                            "created_at": row.created_at.isoformat(),
                        }
                        for row in rows
                    ]
        except Exception:
            pass
    return list(_MEMORY_INBOX)[:limit]


async def clear_dev_inbox_messages(
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> None:
    _MEMORY_INBOX.clear()
    if session_factory is not None:
        try:
            async with session_factory() as session:
                await session.execute(delete(DevNotificationInbox))
                await session.commit()
        except Exception:
            pass

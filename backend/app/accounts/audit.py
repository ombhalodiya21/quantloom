"""Append-only security and administrator audit events."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from .models import SecurityAuditLog


async def append_audit_event(
    session: AsyncSession,
    event_type: str,
    *,
    actor_user_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    details: dict[str, str | int | bool | None] | None = None,
) -> None:
    session.add(
        SecurityAuditLog(
            id=str(uuid.uuid4()),
            actor_user_id=actor_user_id,
            event_type=event_type[:64],
            target_type=target_type[:64] if target_type else None,
            target_id=target_id[:128] if target_id else None,
            details=details or {},
            created_at=datetime.now(UTC),
        )
    )
    await session.flush()

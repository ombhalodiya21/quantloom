"""Append-only, cryptographically hash-chained security and administrator audit events."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import SecurityAuditLog

GENESIS_HASH = "0" * 64
_audit_locks: dict[int, asyncio.Lock] = {}


def _get_audit_lock() -> asyncio.Lock:
    loop_id = id(asyncio.get_running_loop())
    lock = _audit_locks.get(loop_id)
    if lock is None:
        lock = asyncio.Lock()
        _audit_locks[loop_id] = lock
    return lock


def _normalize_ts(dt: datetime) -> str:
    aware = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return aware.isoformat()


def compute_security_audit_hash(
    *,
    prev_hash: str,
    chain_seq: int,
    row_id: str,
    actor_user_id: str | None,
    event_type: str,
    target_type: str | None,
    target_id: str | None,
    details: dict[str, Any],
    created_at: datetime,
) -> str:
    """Compute canonical SHA-256 digest linking each audit entry to the previous entry."""
    payload = {
        "prev_hash": prev_hash,
        "chain_seq": int(chain_seq),
        "id": row_id,
        "actor_user_id": actor_user_id,
        "event_type": event_type,
        "target_type": target_type,
        "target_id": target_id,
        "details": details,
        "created_at": _normalize_ts(created_at),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def append_audit_event(
    session: AsyncSession,
    event_type: str,
    *,
    actor_user_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    details: dict[str, str | int | bool | None] | None = None,
) -> SecurityAuditLog:
    """Append a hash-chained security audit entry and flush it into the active transaction."""
    clean_event = event_type[:64]
    clean_target_type = target_type[:64] if target_type else None
    clean_target_id = target_id[:128] if target_id else None
    clean_details = details or {}
    row_id = str(uuid.uuid4())
    now = datetime.now(UTC)

    async with _get_audit_lock():
        last = await session.scalar(
            select(SecurityAuditLog)
            .order_by(SecurityAuditLog.chain_seq.desc(), SecurityAuditLog.created_at.desc())
            .limit(1)
        )
        prev_hash = (last.entry_hash or GENESIS_HASH) if last is not None else GENESIS_HASH
        next_seq = (int(last.chain_seq) + 1) if last is not None else 1
        entry_hash = compute_security_audit_hash(
            prev_hash=prev_hash,
            chain_seq=next_seq,
            row_id=row_id,
            actor_user_id=actor_user_id,
            event_type=clean_event,
            target_type=clean_target_type,
            target_id=clean_target_id,
            details=clean_details,
            created_at=now,
        )
        row = SecurityAuditLog(
            id=row_id,
            chain_seq=next_seq,
            actor_user_id=actor_user_id,
            event_type=clean_event,
            target_type=clean_target_type,
            target_id=clean_target_id,
            details=clean_details,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
            created_at=now,
        )
        session.add(row)
        await session.flush()
        return row


async def verify_security_audit_chain(session: AsyncSession) -> dict[str, Any]:
    """Verify hash-chain integrity across all chained SecurityAuditLog records."""
    rows = list(
        (
            await session.scalars(
                select(SecurityAuditLog).order_by(
                    SecurityAuditLog.chain_seq.asc(), SecurityAuditLog.created_at.asc()
                )
            )
        ).all()
    )
    expected_prev = GENESIS_HASH
    checked = 0
    for row in rows:
        if not row.entry_hash:
            continue
        checked += 1
        if row.prev_hash != expected_prev:
            return {
                "valid": False,
                "checked": checked,
                "broken_id": row.id,
                "reason": "prev_hash mismatch",
            }
        recomputed = compute_security_audit_hash(
            prev_hash=row.prev_hash,
            chain_seq=int(row.chain_seq),
            row_id=row.id,
            actor_user_id=row.actor_user_id,
            event_type=row.event_type,
            target_type=row.target_type,
            target_id=row.target_id,
            details=dict(row.details or {}),
            created_at=row.created_at,
        )
        if recomputed != row.entry_hash:
            return {
                "valid": False,
                "checked": checked,
                "broken_id": row.id,
                "reason": "entry_hash mismatch",
            }
        expected_prev = row.entry_hash

    return {
        "valid": True,
        "checked": checked,
        "broken_id": None,
        "head_hash": expected_prev,
    }

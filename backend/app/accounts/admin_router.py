"""Global administrator console APIs and append-only audit stream."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..paper.models import PaperStrategyRun
from ..projects.models import Project
from ..risk.manager import verify_risk_audit_chain
from .audit import append_audit_event, verify_security_audit_chain
from .dependencies import require_global_admin
from .models import ApiToken, EmailVerificationToken, SecurityAuditLog, User
from .router import _issue_link, db_session, verification_resend_limiter

router = APIRouter(prefix="/api/admin", tags=["global-admin"])
AdminId = Annotated[str, Depends(require_global_admin)]
DbSession = Annotated[AsyncSession, Depends(db_session)]


class AdminUserPatch(BaseModel):
    email_verified: bool | None = None
    is_active: bool | None = None
    role: Literal["GLOBAL_ADMIN", "USER"] | None = None
    is_global_admin: bool | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> AdminUserPatch:
        if all(value is None for value in self.model_dump().values()):
            raise ValueError("At least one account property must be supplied.")
        if (
            self.role is not None
            and self.is_global_admin is not None
            and self.is_global_admin != (self.role == "GLOBAL_ADMIN")
        ):
            raise ValueError("role and is_global_admin must agree.")
        return self


def _user_admin_view(user: User) -> dict[str, object]:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "is_global_admin": user.is_global_admin,
        "email_verified": user.email_verified,
        "email_verified_at": user.email_verified_at,
        "is_active": user.is_active,
        "created_at": user.created_at,
    }


@router.get("/overview")
async def admin_overview(request: Request, _admin_id: AdminId, session: DbSession):
    total = int(await session.scalar(select(func.count(User.id))) or 0)
    verified = int(
        await session.scalar(select(func.count(User.id)).where(User.email_verified.is_(True))) or 0
    )
    active_projects = int(await session.scalar(select(func.count(Project.id))) or 0)
    paper_runs = int(
        await session.scalar(
            select(func.count(PaperStrategyRun.id)).where(PaperStrategyRun.status == "RUNNING")
        )
        or 0
    )
    live_runs = sum(
        1 for run in request.app.state.live_strategy_runs.values() if run.status == "RUNNING"
    )
    registry = request.app.state.market_registry
    return {
        "users_total": total,
        "users_verified": verified,
        "users_unverified": max(0, total - verified),
        "projects_active": active_projects,
        "active_paper_runs": paper_runs,
        "active_live_runs": live_runs,
        "sandbox_mode": settings.resolved_sandbox_mode,
        "broker_health": [
            {"provider": status.provider, "configured": status.configured, "badge": status.badge}
            for status in registry.provider_statuses()
        ],
    }


@router.get("/users")
async def admin_list_users(
    _admin_id: AdminId,
    session: DbSession,
    q: str | None = Query(default=None, max_length=254),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    query = select(User)
    count_query = select(func.count(User.id))
    if q and q.strip():
        needle = f"%{q.strip().lower()}%"
        criterion = func.lower(User.email).like(needle) | func.lower(User.full_name).like(needle)
        query = query.where(criterion)
        count_query = count_query.where(criterion)
    users = (
        await session.scalars(query.order_by(User.created_at.desc()).offset(offset).limit(limit))
    ).all()
    total = int(await session.scalar(count_query) or 0)
    return {"items": [_user_admin_view(user) for user in users], "total": total}


@router.patch("/users/{user_id}")
async def admin_update_user(
    user_id: str,
    payload: AdminUserPatch,
    admin_id: AdminId,
    session: DbSession,
):
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    updates = payload.model_dump(exclude_none=True)
    requested_admin = updates.get("is_global_admin")
    if "role" in updates:
        requested_admin = updates["role"] == "GLOBAL_ADMIN"
    role_changes_to_user = requested_admin is False and user.is_global_admin
    disabling_self = user.id == admin_id and updates.get("is_active") is False
    demoting_self = user.id == admin_id and role_changes_to_user
    if disabling_self or demoting_self:
        raise HTTPException(
            status_code=400, detail="You cannot disable or demote your own account."
        )
    if requested_admin and not user.is_active and updates.get("is_active") is not True:
        raise HTTPException(status_code=400, detail="Activate the account before promoting it.")
    if requested_admin and updates.get("is_active") is False:
        raise HTTPException(status_code=400, detail="A Global Admin account must remain active.")

    if (role_changes_to_user or updates.get("is_active") is False) and user.is_global_admin:
        active_admins = int(
            await session.scalar(
                select(func.count(User.id)).where(
                    User.role == "GLOBAL_ADMIN",
                    User.is_global_admin.is_(True),
                    User.is_active.is_(True),
                )
            )
            or 0
        )
        if active_admins <= 1:
            raise HTTPException(
                status_code=400, detail="At least one active Global Admin must remain."
            )

    now = datetime.now(UTC)
    audit_changes: dict[str, str | int | bool | None] = {}
    if requested_admin is not None:
        user.is_global_admin = bool(requested_admin)
        user.role = "GLOBAL_ADMIN" if requested_admin else "USER"
        if requested_admin:
            user.email_verified = True
            user.email_verified_at = user.email_verified_at or now
        audit_changes["role"] = user.role
    if "is_active" in updates:
        user.is_active = bool(updates["is_active"])
        user.disabled_at = None if user.is_active else now
        audit_changes["is_active"] = user.is_active
        user.auth_version += 1
        await session.execute(
            update(ApiToken)
            .where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
    if "email_verified" in updates:
        verified_value = bool(updates["email_verified"])
        if user.is_global_admin and not verified_value:
            raise HTTPException(
                status_code=400, detail="Global Admin accounts must remain verified."
            )
        user.email_verified = verified_value
        user.email_verified_at = now if verified_value else None
        await session.execute(
            update(EmailVerificationToken)
            .where(
                EmailVerificationToken.user_id == user.id,
                EmailVerificationToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        audit_changes["email_verified"] = verified_value
    if requested_admin is not None:
        user.auth_version += 1

    await append_audit_event(
        session,
        "ADMIN_USER_UPDATED",
        actor_user_id=admin_id,
        target_type="user",
        target_id=user.id,
        details=audit_changes,
    )
    await session.commit()
    await session.refresh(user)
    return _user_admin_view(user)


@router.post("/users/{user_id}/resend-verification")
async def admin_resend_verification(
    user_id: str,
    request: Request,
    admin_id: AdminId,
    session: DbSession,
):
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.email_verified or not user.is_active:
        return {"message": "The account is already verified."}
    client = request.client.host if request.client else "unknown"
    try:
        await verification_resend_limiter.check(f"admin-resend:{client}:{user.id}")
    except HTTPException as exc:
        raise HTTPException(
            status_code=429, detail="Verification email was recently sent."
        ) from exc
    await _issue_link(session, user, "verify")
    await append_audit_event(
        session,
        "ADMIN_VERIFICATION_RESENT",
        actor_user_id=admin_id,
        target_type="user",
        target_id=user.id,
    )
    await session.commit()
    return {"message": "Verification email sent when delivery is available."}


@router.get("/audit-logs")
async def admin_audit_logs(
    _admin_id: AdminId,
    session: DbSession,
    event_type: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    query = select(SecurityAuditLog)
    count_query = select(func.count(SecurityAuditLog.id))
    if event_type:
        query = query.where(SecurityAuditLog.event_type == event_type)
        count_query = count_query.where(SecurityAuditLog.event_type == event_type)
    rows = (
        await session.scalars(
            query.order_by(SecurityAuditLog.created_at.desc()).offset(offset).limit(limit)
        )
    ).all()
    total = int(await session.scalar(count_query) or 0)
    return {
        "items": [
            {
                "id": row.id,
                "chain_seq": row.chain_seq,
                "actor_user_id": row.actor_user_id,
                "event_type": row.event_type,
                "target_type": row.target_type,
                "target_id": row.target_id,
                "details": row.details,
                "prev_hash": row.prev_hash,
                "entry_hash": row.entry_hash,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        "total": total,
    }


@router.get("/audit-logs/verify")
async def admin_verify_audit_chains(_admin_id: AdminId, session: DbSession):
    sec_chain = await verify_security_audit_chain(session)
    risk_chain = await verify_risk_audit_chain(session)
    return {
        "valid": bool(sec_chain["valid"] and risk_chain["valid"]),
        "security_chain": sec_chain,
        "risk_chain": risk_chain,
    }

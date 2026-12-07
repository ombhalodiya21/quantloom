"""Authorization dependencies for account and global-administrator routes."""

from __future__ import annotations

from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..security import require_api_auth
from .models import User


async def require_global_admin(request: Request) -> str:
    """Require a verified interactive account session with the Global Admin role."""
    await require_api_auth(request)
    user_id = getattr(request.state, "user_id", None)
    auth_method = getattr(request.state, "auth_method", None)
    if not user_id or auth_method is None:
        raise HTTPException(status_code=401, detail="Account session is required.")
    if auth_method != "account_session":
        raise HTTPException(status_code=403, detail="Global Admin access is required.")
    factory = getattr(request.app.state, "paper_session_factory", None)
    if not user_id or factory is None:
        raise HTTPException(status_code=401, detail="Account session is required.")
    async with factory() as session:
        user = await session.get(User, str(user_id))
        if user is None or not user.is_active:
            raise HTTPException(status_code=401, detail="Account is unavailable.")
        if user.role != "GLOBAL_ADMIN" or not user.is_global_admin or not user.email_verified:
            raise HTTPException(status_code=403, detail="Global Admin access is required.")
    return str(user_id)


async def has_global_admin_role(session: AsyncSession, user_id: str) -> bool:
    user = await session.get(User, user_id)
    return bool(
        user
        and user.is_active
        and user.email_verified
        and user.role == "GLOBAL_ADMIN"
        and user.is_global_admin
    )

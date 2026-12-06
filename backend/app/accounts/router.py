"""Account authentication, credential management, and self-hosted billing routes."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import smtplib
import uuid
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from ssl import create_default_context
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..security import SlidingWindowRateLimiter, auth_session_store, require_api_auth
from .models import ApiToken, EmailVerificationToken, PasswordResetToken, Subscription, User

router = APIRouter(tags=["accounts"])
logger = logging.getLogger("quantloom.accounts")
password_hasher = PasswordHasher()
SCOPES = {"read", "backtest", "paper", "live"}
COOKIE = "quantloom_session"
auth_rate_limiter = SlidingWindowRateLimiter(max_requests=12, window_seconds=900)


async def _rate_limit(request: Request, event: str) -> None:
    client = request.client.host if request.client else "unknown"
    await auth_rate_limiter.check(f"auth:{event}:{client}")


class Signup(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    full_name: str = Field(min_length=1, max_length=120)


class Login(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class TokenPayload(BaseModel):
    token: str = Field(min_length=20, max_length=256)


class EmailPayload(BaseModel):
    email: EmailStr


class ResetPassword(TokenPayload):
    password: str = Field(min_length=12, max_length=256)


class ProfilePatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    timezone: str | None = Field(default=None, max_length=64)
    theme_pref: Literal["light", "dark", "system"] | None = None


class ChangePassword(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    scopes: list[Literal["read", "backtest", "paper", "live"]] = Field(min_length=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


class Checkout(BaseModel):
    plan: Literal["self_hosted", "pro", "team"]


async def db_session(request: Request):
    await request.app.state.ensure_paper_ready()
    async with request.app.state.paper_session_factory() as session:
        yield session


async def require_user(request: Request) -> str:
    await require_api_auth(request)
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="A verified account session is required.")
    return str(user_id)


def token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


async def _dispatch_link(kind: str, email: str, link: str) -> None:
    """Deliver through configured SMTP, or emit a redacted structured development event."""
    if settings.auth_smtp_host:
        message = EmailMessage()
        message["Subject"] = (
            "QuantLoom email verification" if kind == "verify" else "QuantLoom password reset"
        )
        message["From"] = settings.auth_email_from
        message["To"] = email
        message.set_content(f"Use this one-time link within the allowed period: {link}")

        def send() -> None:
            with smtplib.SMTP(
                settings.auth_smtp_host, settings.auth_smtp_port, timeout=10
            ) as client:
                client.starttls(context=create_default_context())
                if settings.auth_smtp_username:
                    client.login(settings.auth_smtp_username, settings.auth_smtp_password)
                client.send_message(message)

        await asyncio.to_thread(send)
        logger.info("auth_email_sent event=%s recipient_hash=%s", kind, token_hash(email)[:12])
        return
    logger.info("auth_dev_link event=%s url=%s", kind, link)


async def _issue_link(session: AsyncSession, user: User, kind: str) -> str:
    raw = secrets.token_urlsafe(32)
    digest = token_hash(raw)
    model = EmailVerificationToken if kind == "verify" else PasswordResetToken
    session.add(
        model(
            token_hash=digest,
            user_id=user.id,
            expires_at=datetime.now(UTC) + timedelta(hours=24 if kind == "verify" else 1),
        )
    )
    await session.commit()
    route = "verify-email" if kind == "verify" else "reset-password"
    link = f"{settings.auth_public_url.rstrip('/')}/{route}?token={raw}"
    await _dispatch_link(kind, user.email, link)
    return raw


@router.post("/api/auth/signup", status_code=202)
async def signup(
    request: Request,
    payload: Signup,
    session: Annotated[AsyncSession, Depends(db_session)],
):
    await _rate_limit(request, "signup")
    email = str(payload.email).lower().strip()
    existing = await session.scalar(select(User).where(User.email == email))
    if existing is not None:
        return {"accepted": True}
    user = User(
        id=str(uuid.uuid4()),
        email=email,
        password_hash=password_hasher.hash(payload.password),
        full_name=payload.full_name.strip(),
    )
    session.add(user)
    await session.commit()
    await _issue_link(session, user, "verify")
    return {"accepted": True}


@router.post("/api/auth/verify-email")
async def verify_email(
    request: Request,
    payload: TokenPayload,
    session: Annotated[AsyncSession, Depends(db_session)],
):
    await _rate_limit(request, "verify")
    row = await session.get(EmailVerificationToken, token_hash(payload.token))
    if row is None or row.used_at is not None or _aware(row.expires_at) <= datetime.now(UTC):
        raise HTTPException(status_code=400, detail="Verification link is invalid or expired.")
    user = await session.get(User, row.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail="Verification link is invalid or expired.")
    row.used_at = datetime.now(UTC)
    user.email_verified = True
    await session.commit()
    return {"verified": True}


@router.post("/api/auth/resend-verification", status_code=202)
async def resend_verification(
    request: Request,
    payload: EmailPayload,
    session: Annotated[AsyncSession, Depends(db_session)],
):
    await _rate_limit(request, "resend")
    user = await session.scalar(select(User).where(User.email == str(payload.email).lower()))
    if user is not None and not user.email_verified:
        await _issue_link(session, user, "verify")
    return {"accepted": True}


@router.post("/api/auth/login")
async def login(
    request: Request,
    payload: Login,
    response: Response,
    session: Annotated[AsyncSession, Depends(db_session)],
):
    await _rate_limit(request, "login")
    user = await session.scalar(select(User).where(User.email == str(payload.email).lower()))
    try:
        valid = user is not None and password_hasher.verify(user.password_hash, payload.password)
    except (VerificationError, VerifyMismatchError, InvalidHashError):
        valid = False
    if not valid or user is None:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    if not user.email_verified:
        raise HTTPException(status_code=403, detail="Verify your email before signing in.")
    issued = auth_session_store.issue_session(
        subject=user.id, scope="account", auth_version=user.auth_version, scopes=sorted(SCOPES)
    )
    response.set_cookie(
        COOKIE,
        issued["access_token"],
        httponly=True,
        secure=settings.environment.lower() == "production",
        samesite="lax",
        max_age=issued["expires_in"],
        path="/",
    )
    return {**issued, "user": _user_view(user)}


def _user_view(user: User) -> dict[str, object]:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "timezone": user.timezone,
        "email_verified": user.email_verified,
        "theme_pref": user.theme_pref,
    }


@router.post("/api/auth/logout")
async def logout(request: Request, response: Response):
    auth = request.headers.get("authorization", "")
    raw = (
        auth[7:].strip() if auth.lower().startswith("bearer ") else request.cookies.get(COOKIE, "")
    )
    if raw:
        try:
            decoded = await auth_session_store.verify_session_jwt(raw)
            await auth_session_store.revoke_jti(str(decoded["jti"]), int(decoded["exp"]))
        except HTTPException:
            pass
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax")
    return {"logged_out": True}


@router.get("/api/auth/me")
async def me(
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
):
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Account is unavailable.")
    return _user_view(user)


@router.post("/api/auth/forgot-password", status_code=202)
async def forgot_password(
    request: Request,
    payload: EmailPayload,
    session: Annotated[AsyncSession, Depends(db_session)],
):
    await _rate_limit(request, "forgot")
    user = await session.scalar(select(User).where(User.email == str(payload.email).lower()))
    if user is not None:
        await _issue_link(session, user, "reset")
    return {"accepted": True}


@router.post("/api/auth/reset-password")
async def reset_password(
    request: Request,
    payload: ResetPassword,
    session: Annotated[AsyncSession, Depends(db_session)],
):
    await _rate_limit(request, "reset")
    row = await session.get(PasswordResetToken, token_hash(payload.token))
    if row is None or row.used_at is not None or _aware(row.expires_at) <= datetime.now(UTC):
        raise HTTPException(status_code=400, detail="Password reset link is invalid or expired.")
    user = await session.get(User, row.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail="Password reset link is invalid or expired.")
    row.used_at = datetime.now(UTC)
    user.password_hash = password_hasher.hash(payload.password)
    user.auth_version += 1
    await session.execute(
        ApiToken.__table__.update()
        .where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await session.commit()
    return {"reset": True}


@router.patch("/api/account/profile")
async def update_profile(
    payload: ProfilePatch,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
):
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Account is unavailable.")
    updates = payload.model_dump(exclude_unset=True)
    if "timezone" in updates:
        try:
            ZoneInfo(updates["timezone"])
        except (ZoneInfoNotFoundError, TypeError):
            raise HTTPException(status_code=422, detail="Unknown timezone.") from None
    for key, value in updates.items():
        setattr(user, key, value.strip() if key == "full_name" and value else value)
    await session.commit()
    return _user_view(user)


@router.post("/api/account/change-password")
async def change_password(
    payload: ChangePassword,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
):
    user = await session.get(User, user_id)
    try:
        valid_password = user is not None and password_hasher.verify(
            user.password_hash, payload.current_password
        )
    except (VerificationError, VerifyMismatchError, InvalidHashError):
        valid_password = False
    if not valid_password or user is None:
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    user.password_hash = password_hasher.hash(payload.new_password)
    user.auth_version += 1
    await session.execute(
        ApiToken.__table__.update()
        .where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await session.commit()
    return {"changed": True}


@router.get("/api/account/tokens")
async def list_tokens(
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
):
    rows = (
        await session.scalars(
            select(ApiToken).where(ApiToken.user_id == user_id).order_by(ApiToken.created_at.desc())
        )
    ).all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "prefix": row.prefix,
            "scopes": row.scopes,
            "created_at": row.created_at,
            "last_used_at": row.last_used_at,
            "expires_at": row.expires_at,
            "revoked_at": row.revoked_at,
        }
        for row in rows
    ]


@router.post("/api/account/tokens")
async def create_token(
    payload: TokenCreate,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
):
    raw = "ql_" + secrets.token_urlsafe(36)
    row = ApiToken(
        id=str(uuid.uuid4()),
        user_id=user_id,
        name=payload.name.strip(),
        prefix=raw[:15],
        token_hash=token_hash(raw),
        scopes=sorted(set(payload.scopes)),
        expires_at=datetime.now(UTC) + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days
        else None,
    )
    session.add(row)
    await session.commit()
    return {
        "id": row.id,
        "name": row.name,
        "prefix": row.prefix,
        "scopes": row.scopes,
        "token": raw,
        "expires_at": row.expires_at,
    }


@router.delete("/api/account/tokens/{token_id}")
async def revoke_token(
    token_id: str,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
):
    row = await session.scalar(
        select(ApiToken).where(ApiToken.id == token_id, ApiToken.user_id == user_id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Token not found.")
    row.revoked_at = datetime.now(UTC)
    await session.commit()
    return {"revoked": True}


@router.get("/api/billing/subscription")
async def get_subscription(
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
):
    row = await session.scalar(select(Subscription).where(Subscription.user_id == user_id))
    if row is None:
        row = Subscription(id=str(uuid.uuid4()), user_id=user_id)
        session.add(row)
        await session.commit()
    token_count = await session.scalar(
        select(func.count(ApiToken.id)).where(
            ApiToken.user_id == user_id, ApiToken.revoked_at.is_(None)
        )
    )
    token_limit = {"self_hosted": 10, "pro": 50, "team": 200}.get(row.plan, 10)
    return {
        "plan": row.plan,
        "status": row.status,
        "period_end": row.period_end,
        "invoices": row.invoices,
        "billing_provider": row.billing_provider,
        "stripe_ready": False,
        "usage": {"api_tokens": int(token_count or 0), "api_tokens_limit": token_limit},
    }


@router.post("/api/billing/checkout")
async def switch_plan(
    payload: Checkout,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
):
    row = await session.scalar(select(Subscription).where(Subscription.user_id == user_id))
    if row is None:
        row = Subscription(id=str(uuid.uuid4()), user_id=user_id)
        session.add(row)
    row.plan = payload.plan
    row.status = "active" if payload.plan == "self_hosted" else "preview"
    row.billing_provider = "local"
    await session.commit()
    return {
        "plan": row.plan,
        "status": row.status,
        "billing_provider": row.billing_provider,
        "stripe_ready": False,
    }

"""Account authentication, credential management, and self-hosted billing routes."""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..notifications.email_service import send_account_email
from ..risk.vault import FernetCredentialVault
from ..security import (
    SlidingWindowRateLimiter,
    auth_session_store,
    get_user_daily_usage,
    hash_credential_token,
    require_api_auth,
    require_verified_email,
)
from .audit import append_audit_event
from .models import (
    ApiToken,
    EmailVerificationToken,
    PasswordResetToken,
    SecurityAuditLog,
    Subscription,
    User,
    UserPasskey,
)

router = APIRouter(tags=["accounts"])
password_hasher = PasswordHasher()
SCOPES = {"read", "backtest", "paper", "live"}
COOKIE = "quantloom_session"
auth_rate_limiter = SlidingWindowRateLimiter(max_requests=12, window_seconds=900)
verification_resend_limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=60)
GENERIC_RESEND_MESSAGE = "If the account needs verification, a new link will be sent."


async def _rate_limit(request: Request, event: str) -> None:
    client = request.client.host if request.client else "unknown"
    await auth_rate_limiter.check(f"auth:{event}:{client}")


_COMMON_WEAK_PASSWORDS = frozenset(
    {
        "password1234",
        "password123456",
        "quantloom1234",
        "123456789012",
        "qwertyuiop12",
        "letmein12345",
        "welcome12345",
    }
)


def _validate_password_strength(value: str) -> str:
    stripped = value.strip()
    if len(stripped) < 12 or len(value) > 256:
        raise ValueError("Password must be between 12 and 256 characters.")
    if value.lower() in _COMMON_WEAK_PASSWORDS:
        raise ValueError("Choose a less predictable password.")
    has_upper = any("A" <= ch <= "Z" for ch in value)
    has_lower = any("a" <= ch <= "z" for ch in value)
    has_digit_or_sym = any(ch.isdigit() or not ch.isalnum() for ch in value)
    if not (has_upper and has_lower and has_digit_or_sym):
        raise ValueError(
            "Password must include uppercase, lowercase, and at least one number or symbol."
        )
    return value


class Signup(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    full_name: str = Field(min_length=1, max_length=120)
    timezone: str | None = Field(default=None, max_length=64)

    @field_validator("password")
    @classmethod
    def _strong_password(cls, value: str) -> str:
        return _validate_password_strength(value)

    @field_validator("timezone")
    @classmethod
    def _valid_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            return None
        try:
            ZoneInfo(clean)
        except (ZoneInfoNotFoundError, TypeError):
            raise ValueError("Unknown timezone.") from None
        return clean


class Login(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, max_length=12)


class TotpVerifyPayload(BaseModel):
    code: str = Field(..., min_length=6, max_length=12)


class TotpDisablePayload(BaseModel):
    code: str = Field(..., min_length=6, max_length=12)
    password: str = Field(..., min_length=1, max_length=256)


class GdprDeletePayload(BaseModel):
    confirm: Literal["DELETE MY ACCOUNT"]
    password: str | None = Field(default=None, max_length=256)


class TokenPayload(BaseModel):
    token: str = Field(min_length=20, max_length=256)


class EmailPayload(BaseModel):
    email: EmailStr


class ResetPassword(TokenPayload):
    password: str = Field(min_length=12, max_length=256)

    @field_validator("password")
    @classmethod
    def _strong_reset_password(cls, value: str) -> str:
        return _validate_password_strength(value)


class ProfilePatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    timezone: str | None = Field(default=None, max_length=64)
    theme_pref: Literal["light", "dark", "system"] | None = None


class ChangePassword(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)

    @field_validator("new_password")
    @classmethod
    def _strong_new_password(cls, value: str) -> str:
        return _validate_password_strength(value)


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
        raise HTTPException(status_code=401, detail="A signed-in account session is required.")
    return str(user_id)


def _get_vault(request: Request) -> FernetCredentialVault:
    vault = getattr(request.app.state, "credential_vault", None)
    if isinstance(vault, FernetCredentialVault):
        return vault
    return FernetCredentialVault(
        session_factory=request.app.state.paper_session_factory,
        master_key=settings.master_encryption_key,
    )


def _verify_user_totp(vault: FernetCredentialVault, user: User, code: str) -> bool:
    if not user.totp_secret_encrypted:
        return False
    try:
        payload = vault.decrypt_dict(user.totp_secret_encrypted)
    except ValueError:
        return False
    secret = str(payload.get("secret", "")).strip()
    if not secret:
        return False
    clean_code = code.strip().replace(" ", "")
    return bool(pyotp.TOTP(secret).verify(clean_code, valid_window=1))


def token_hash(raw: str) -> str:
    return hash_credential_token(raw)


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


async def _dispatch_link(kind: str, email: str, link: str) -> None:
    """Dispatch without including the one-time link in public logs or responses."""
    await send_account_email(kind=kind, email=email, full_name=email.split("@", 1)[0], link=link)


async def _issue_link(session: AsyncSession, user: User, kind: str) -> None:
    raw = secrets.token_urlsafe(32)
    digest = (
        hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if kind == "verify"
        else token_hash(raw)
    )
    model = EmailVerificationToken if kind == "verify" else PasswordResetToken
    if kind == "verify":
        await session.execute(
            update(EmailVerificationToken)
            .where(
                EmailVerificationToken.user_id == user.id,
                EmailVerificationToken.used_at.is_(None),
            )
            .values(used_at=datetime.now(UTC))
        )
    else:
        await session.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=datetime.now(UTC))
        )
    session.add(
        model(
            **({"id": str(uuid.uuid4())} if kind == "verify" else {}),
            token_hash=digest,
            user_id=user.id,
            expires_at=datetime.now(UTC) + timedelta(hours=24 if kind == "verify" else 1),
        )
    )
    await session.commit()
    route = "verify-email" if kind == "verify" else "reset-password"
    link = f"{settings.app_public_url.rstrip('/')}/{route}?token={raw}"
    await _dispatch_link(kind, user.email, link)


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
        timezone=payload.timezone or "UTC",
        role="USER",
        is_global_admin=False,
        email_verified=False,
        is_active=True,
    )
    session.add(user)
    await append_audit_event(
        session,
        "AUTH_SIGNUP",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
    )
    await session.commit()
    await _issue_link(session, user, "verify")
    return {"accepted": True}


async def _verify_email_token(token: str, session: AsyncSession) -> dict[str, bool]:
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    row = await session.scalar(
        select(EmailVerificationToken).where(EmailVerificationToken.token_hash == digest)
    )
    now = datetime.now(UTC)
    if (
        row is None
        or not hmac.compare_digest(row.token_hash, digest)
        or row.used_at is not None
        or _aware(row.expires_at) <= now
    ):
        raise HTTPException(status_code=400, detail="Verification link is invalid or expired.")
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail="Verification link is invalid or expired.")
    consumed = await session.execute(
        update(EmailVerificationToken)
        .where(
            EmailVerificationToken.id == row.id,
            EmailVerificationToken.token_hash == digest,
            EmailVerificationToken.used_at.is_(None),
        )
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if cast(CursorResult[Any], consumed).rowcount != 1:
        raise HTTPException(status_code=400, detail="Verification link is invalid or expired.")
    user.email_verified = True
    user.email_verified_at = now
    await append_audit_event(
        session,
        "AUTH_EMAIL_VERIFIED",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
    )
    await session.commit()
    return {"verified": True}


@router.post("/api/auth/verify-email")
async def verify_email(
    request: Request,
    payload: TokenPayload,
    session: Annotated[AsyncSession, Depends(db_session)],
):
    await _rate_limit(request, "verify")
    return await _verify_email_token(payload.token, session)


@router.get("/api/auth/verify-email")
async def verify_email_from_link(
    request: Request,
    session: Annotated[AsyncSession, Depends(db_session)],
    token: str = Query(min_length=20, max_length=256),
):
    await _rate_limit(request, "verify")
    return await _verify_email_token(token, session)


@router.post("/api/auth/resend-verification", status_code=200)
async def resend_verification(
    request: Request,
    payload: EmailPayload,
    session: Annotated[AsyncSession, Depends(db_session)],
):
    email = str(payload.email).lower().strip()
    client = request.client.host if request.client else "unknown"
    limiter_key = hashlib.sha256(email.encode("utf-8")).hexdigest()
    try:
        await verification_resend_limiter.check(f"resend:{client}:{limiter_key}")
        await _rate_limit(request, "resend")
    except HTTPException:
        return {"message": GENERIC_RESEND_MESSAGE}
    user = await session.scalar(select(User).where(User.email == email))
    if user is not None and user.is_active and not user.email_verified:
        await _issue_link(session, user, "verify")
        await append_audit_event(
            session,
            "AUTH_VERIFICATION_RESENT",
            actor_user_id=user.id,
            target_type="user",
            target_id=user.id,
        )
        await session.commit()
    return {"message": GENERIC_RESEND_MESSAGE}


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
        await append_audit_event(
            session,
            "AUTH_LOGIN_FAILED",
            details={"email_hash": hashlib.sha256(str(payload.email).lower().encode()).hexdigest()},
        )
        await session.commit()
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    if not user.is_active:
        await append_audit_event(
            session,
            "AUTH_LOGIN_DISABLED",
            target_type="user",
            target_id=user.id,
        )
        await session.commit()
        raise HTTPException(
            status_code=403,
            detail={"code": "ACCOUNT_DISABLED", "detail": "This account is disabled."},
        )
    if user.totp_enabled:
        if not payload.totp_code or not payload.totp_code.strip():
            raise HTTPException(
                status_code=401,
                detail={
                    "code": "TOTP_REQUIRED",
                    "detail": "Enter your 6-digit authenticator 2FA code to complete sign-in.",
                    "requires_2fa": True,
                },
            )
        vault = _get_vault(request)
        if not _verify_user_totp(vault, user, payload.totp_code):
            await append_audit_event(
                session,
                "AUTH_TOTP_FAILED",
                actor_user_id=user.id,
                target_type="user",
                target_id=user.id,
            )
            await session.commit()
            raise HTTPException(status_code=401, detail="Invalid 2FA authenticator code.")
    await append_audit_event(
        session,
        "AUTH_LOGIN_SUCCEEDED",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
    )
    await session.commit()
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


def _user_view(user: User, *, has_passkey: bool | None = None) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "timezone": user.timezone,
        "email_verified": user.email_verified,
        "email_verified_at": user.email_verified_at.isoformat() if user.email_verified_at else None,
        "is_active": user.is_active,
        "role": user.role,
        "is_global_admin": user.is_global_admin,
        "theme_pref": user.theme_pref,
        "oauth_provider": user.oauth_provider,
        "avatar_url": user.avatar_url,
        "totp_enabled": bool(user.totp_enabled),
    }
    if has_passkey is not None:
        payload["has_passkey"] = has_passkey
    return payload


@router.post("/api/auth/logout")
async def logout(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(db_session)],
):
    auth = request.headers.get("authorization", "")
    raw = (
        auth[7:].strip() if auth.lower().startswith("bearer ") else request.cookies.get(COOKIE, "")
    )
    if raw:
        with contextlib.suppress(HTTPException):
            decoded = await auth_session_store.verify_session_jwt(raw)
            await auth_session_store.revoke_jti(str(decoded["jti"]), int(decoded["exp"]))
            sub = str(decoded.get("sub") or "")
            if sub:
                await append_audit_event(
                    session,
                    "AUTH_LOGOUT",
                    actor_user_id=sub,
                    target_type="user",
                    target_id=sub,
                )
                await session.commit()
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
    passkey_count = await session.scalar(
        select(func.count()).select_from(UserPasskey).where(UserPasskey.user_id == user.id)
    )
    return _user_view(user, has_passkey=bool(passkey_count and int(passkey_count) > 0))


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
        await append_audit_event(
            session,
            "AUTH_PASSWORD_RESET_REQUESTED",
            actor_user_id=user.id,
            target_type="user",
            target_id=user.id,
        )
        await session.commit()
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
        update(ApiToken)
        .where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await append_audit_event(
        session,
        "AUTH_PASSWORD_RESET",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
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
    await append_audit_event(
        session,
        "AUTH_PROFILE_UPDATED",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        details={"fields": ",".join(sorted(updates))},
    )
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
        update(ApiToken)
        .where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await append_audit_event(
        session,
        "AUTH_PASSWORD_CHANGED",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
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


@router.post("/api/account/tokens", dependencies=[Depends(require_verified_email)])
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
    await append_audit_event(
        session,
        "AUTH_API_TOKEN_CREATED",
        actor_user_id=user_id,
        target_type="api_token",
        target_id=row.id,
        details={"scopes": ",".join(row.scopes)},
    )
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
    await append_audit_event(
        session,
        "AUTH_API_TOKEN_REVOKED",
        actor_user_id=user_id,
        target_type="api_token",
        target_id=row.id,
    )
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
    req_today = await get_user_daily_usage(session, user_id)
    req_limit = {"self_hosted": 10000, "pro": 100000, "team": 500000}.get(row.plan, 10000)
    return {
        "plan": row.plan,
        "status": row.status,
        "period_end": row.period_end,
        "invoices": row.invoices,
        "billing_provider": row.billing_provider,
        "stripe_ready": False,
        "usage": {
            "api_tokens": int(token_count or 0),
            "api_tokens_limit": token_limit,
            "api_requests_today": req_today,
            "api_requests_limit": req_limit,
        },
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


@router.post("/api/account/2fa/totp/setup")
async def setup_totp_2fa(
    request: Request,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
) -> dict[str, object]:
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is unavailable.")
    secret = pyotp.random_base32()
    vault = _get_vault(request)
    user.totp_secret_encrypted = vault.encrypt_dict({"secret": secret})
    user.totp_enabled = False
    await append_audit_event(
        session,
        "AUTH_TOTP_SETUP_STARTED",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
    )
    await session.commit()
    provisioning_uri = pyotp.TOTP(secret).provisioning_uri(
        name=user.email,
        issuer_name="QuantLoom",
    )
    return {
        "secret": secret,
        "provisioning_uri": provisioning_uri,
        "totp_enabled": False,
    }


@router.post("/api/account/2fa/totp/verify")
async def verify_totp_2fa(
    request: Request,
    payload: TotpVerifyPayload,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
) -> dict[str, bool]:
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is unavailable.")
    vault = _get_vault(request)
    if not _verify_user_totp(vault, user, payload.code):
        raise HTTPException(status_code=400, detail="Invalid 6-digit authenticator code.")
    user.totp_enabled = True
    await append_audit_event(
        session,
        "AUTH_TOTP_ENABLED",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
    )
    await session.commit()
    return {"enabled": True}


@router.post("/api/account/2fa/totp/disable")
async def disable_totp_2fa(
    request: Request,
    payload: TotpDisablePayload,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
) -> dict[str, bool]:
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is unavailable.")
    valid_pwd: bool = False
    try:
        valid_pwd = bool(password_hasher.verify(user.password_hash, payload.password))
    except (VerificationError, VerifyMismatchError, InvalidHashError):
        valid_pwd = False
    if not valid_pwd:
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    vault = _get_vault(request)
    if user.totp_enabled and not _verify_user_totp(vault, user, payload.code):
        raise HTTPException(status_code=400, detail="Invalid 6-digit authenticator code.")
    user.totp_enabled = False
    user.totp_secret_encrypted = None
    await append_audit_event(
        session,
        "AUTH_TOTP_DISABLED",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
    )
    await session.commit()
    return {"disabled": True}


@router.get("/api/account/gdpr/export")
async def export_gdpr_data(
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
) -> dict[str, Any]:
    from ..projects.models import BacktestRun, Project

    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Account not found.")

    tokens = (await session.scalars(select(ApiToken).where(ApiToken.user_id == user_id))).all()
    passkeys = (
        await session.scalars(select(UserPasskey).where(UserPasskey.user_id == user_id))
    ).all()
    projects = (await session.scalars(select(Project).where(Project.owner_id == user_id))).all()
    project_ids = [p.id for p in projects]
    backtests = (
        (
            await session.scalars(
                select(BacktestRun).where(BacktestRun.project_id.in_(project_ids))
            )
        ).all()
        if project_ids
        else []
    )
    subscription = await session.scalar(
        select(Subscription).where(Subscription.user_id == user_id)
    )
    audit_rows = (
        await session.scalars(
            select(SecurityAuditLog)
            .where(SecurityAuditLog.actor_user_id == user_id)
            .order_by(SecurityAuditLog.created_at.desc())
            .limit(500)
        )
    ).all()

    await append_audit_event(
        session,
        "ACCOUNT_GDPR_EXPORTED",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
    )
    await session.commit()

    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "user": _user_view(user),
        "api_tokens": [
            {
                "id": t.id,
                "name": t.name,
                "prefix": t.prefix,
                "scopes": t.scopes,
                "created_at": t.created_at.isoformat(),
                "revoked_at": t.revoked_at.isoformat() if t.revoked_at else None,
            }
            for t in tokens
        ],
        "passkeys": [
            {
                "id": p.id,
                "label": p.label,
                "transports": p.transports,
                "created_at": p.created_at.isoformat(),
            }
            for p in passkeys
        ],
        "projects": [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "folder": p.folder,
                "tags": p.tags_json,
                "market_preset": p.market_preset,
                "created_at": p.created_at.isoformat(),
            }
            for p in projects
        ],
        "backtest_runs": [
            {
                "id": b.id,
                "project_id": b.project_id,
                "symbol": b.symbol,
                "timeframe": b.timeframe,
                "created_at": b.created_at.isoformat(),
            }
            for b in backtests
        ],
        "subscription": (
            {
                "plan": subscription.plan,
                "status": subscription.status,
                "billing_provider": subscription.billing_provider,
            }
            if subscription
            else None
        ),
        "audit_events": [
            {
                "id": row.id,
                "event_type": row.event_type,
                "target_type": row.target_type,
                "target_id": row.target_id,
                "created_at": row.created_at.isoformat(),
                "entry_hash": row.entry_hash,
            }
            for row in audit_rows
        ],
    }


@router.delete("/api/account/gdpr/delete")
async def delete_gdpr_account(
    request: Request,
    response: Response,
    payload: GdprDeletePayload,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(db_session)],
) -> dict[str, bool]:
    from ..community.explorer import StrategyRating
    from ..education.learn import LearnProgress
    from ..projects.models import Organization, OrgMember, Project
    from ..risk.models import Notification, NotificationPreference

    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Account not found.")
    if user.oauth_provider is None:
        if not payload.password:
            raise HTTPException(
                status_code=400,
                detail="Account password is required to confirm permanent erasure.",
            )
        ok_pwd: bool = False
        try:
            ok_pwd = bool(password_hasher.verify(user.password_hash, payload.password))
        except (VerificationError, VerifyMismatchError, InvalidHashError):
            ok_pwd = False
        if not ok_pwd:
            raise HTTPException(status_code=400, detail="Password confirmation failed.")
    elif payload.password is not None:
        ok_oauth_pwd: bool = False
        try:
            ok_oauth_pwd = bool(password_hasher.verify(user.password_hash, payload.password))
        except (VerificationError, VerifyMismatchError, InvalidHashError):
            ok_oauth_pwd = False
        if not ok_oauth_pwd:
            raise HTTPException(status_code=400, detail="Password confirmation failed.")

    if user.is_global_admin:
        active_admins = int(
            await session.scalar(
                select(func.count(User.id)).where(
                    User.is_global_admin.is_(True),
                    User.is_active.is_(True),
                    User.id != user.id,
                )
            )
            or 0
        )
        if active_admins < 1:
            raise HTTPException(
                status_code=400,
                detail="Cannot erase the sole remaining Global Admin account.",
            )

    # Transfer or clean up Organizations referencing users.id with RESTRICT
    owned_orgs = (
        await session.scalars(select(Organization).where(Organization.created_by == user.id))
    ).all()
    for org in owned_orgs:
        other_member = await session.scalar(
            select(OrgMember).where(
                OrgMember.org_id == org.id,
                OrgMember.user_id != user.id,
            )
        )
        if other_member is not None:
            org.created_by = other_member.user_id
        else:
            await session.delete(org)

    await session.execute(delete(Project).where(Project.owner_id == user.id))
    await session.execute(delete(LearnProgress).where(LearnProgress.user_id == user.id))
    await session.execute(delete(StrategyRating).where(StrategyRating.user_id == user.id))
    await session.execute(
        delete(NotificationPreference).where(NotificationPreference.user_id == user.id)
    )
    await session.execute(delete(Notification).where(Notification.user_id == user.id))
    await session.execute(delete(ApiToken).where(ApiToken.user_id == user.id))
    await session.execute(delete(UserPasskey).where(UserPasskey.user_id == user.id))
    await session.execute(
        delete(EmailVerificationToken).where(EmailVerificationToken.user_id == user.id)
    )
    await session.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    await session.delete(user)

    # Anonymized audit trail entry preserving chain continuity after erasure
    await append_audit_event(
        session,
        "ACCOUNT_GDPR_DELETED",
        actor_user_id=None,
        target_type="user",
        target_id=hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:16],
        details={"erased": True},
    )
    await session.commit()

    auth_hdr = request.headers.get("authorization", "")
    raw = (
        auth_hdr[7:].strip()
        if auth_hdr.lower().startswith("bearer ")
        else request.cookies.get(COOKIE, "")
    )
    if raw and not raw.startswith("ql_"):
        try:
            decoded = await auth_session_store.verify_session_jwt(raw)
            await auth_session_store.revoke_jti(str(decoded["jti"]), int(decoded["exp"]))
        except HTTPException:
            pass
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax")
    return {"deleted": True}

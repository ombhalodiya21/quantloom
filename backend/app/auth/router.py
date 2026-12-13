"""OAuth2 social login, callback persistence, dev-mock session routes, and /api/v1/auth/* API."""

from __future__ import annotations

import contextlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from argon2 import PasswordHasher
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.audit import append_audit_event
from ..accounts.models import ApiToken, User
from ..accounts.router import COOKIE, SCOPES, _user_view, db_session
from ..config import settings
from ..notifications.email_service import pop_or_peek_dev_account_link
from ..security import auth_session_store, hash_credential_token, require_api_auth
from . import oauth as oauth_mod
from .oauth import provider_availability

router = APIRouter(prefix="/api/v1/auth", tags=["oauth"])
_hasher = PasswordHasher()


class DevLoginRequest(BaseModel):
    issue_cli_token: bool = False


def _is_dev_mock_allowed() -> bool:
    avail = provider_availability()
    return avail["dev_mock"]


async def _upsert_social_user(
    session: AsyncSession,
    *,
    email: str,
    full_name: str,
    provider: str,
    subject: str,
    avatar_url: str | None = None,
) -> User:
    clean_email = email.strip().lower()
    user = await session.scalar(select(User).where(User.email == clean_email))
    now = datetime.now(UTC)
    if user is None:
        random_secret = secrets.token_urlsafe(32)
        user = User(
            id=str(uuid.uuid4()),
            email=clean_email,
            password_hash=_hasher.hash(random_secret),
            full_name=full_name.strip() or clean_email.split("@", 1)[0],
            role="USER",
            is_global_admin=False,
            email_verified=True,
            email_verified_at=now,
            is_active=True,
            oauth_provider=provider,
            oauth_subject=subject,
            avatar_url=avatar_url,
        )
        session.add(user)
    else:
        if not user.is_active:
            raise HTTPException(status_code=403, detail="This account is disabled.")
        if full_name.strip():
            user.full_name = full_name.strip()
        user.oauth_provider = provider
        user.oauth_subject = subject
        if avatar_url:
            user.avatar_url = avatar_url
        if not user.email_verified:
            user.email_verified = True
            user.email_verified_at = now
    await append_audit_event(
        session,
        "AUTH_OAUTH_LOGIN",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        details={"provider": provider},
    )
    await session.commit()
    await session.refresh(user)
    return user


async def _issue_cli_token_for_user(session: AsyncSession, user: User) -> str:
    raw = f"ql_{secrets.token_urlsafe(28)}"
    prefix = raw[:15]
    row = ApiToken(
        id=str(uuid.uuid4()),
        user_id=user.id,
        name="QuantLoom CLI Token",
        prefix=prefix,
        token_hash=hash_credential_token(raw),
        scopes=sorted(SCOPES),
        expires_at=datetime.now(UTC) + timedelta(days=30),
    )
    session.add(row)
    await session.commit()
    return raw


def _set_signed_auth_cookie(response: Response, user: User) -> dict[str, Any]:
    issued = auth_session_store.issue_session(
        subject=user.id,
        scope="account",
        auth_version=user.auth_version,
        scopes=sorted(SCOPES),
    )
    response.set_cookie(
        COOKIE,
        issued["access_token"],
        httponly=True,
        secure=settings.environment.strip().lower() == "production",
        samesite="lax",
        max_age=issued["expires_in"],
        path="/",
    )
    return issued


@router.get("/providers")
async def get_auth_providers() -> dict[str, Any]:
    """Return configured social OAuth2 providers and local dev mock availability."""
    avail = provider_availability()
    return {
        **avail,
        "providers": [
            {
                "id": "google",
                "label": "Continue with Google",
                "configured": avail["google"],
                "hint": None if avail["google"] else "Configure in .env (GOOGLE_CLIENT_ID)",
            },
            {
                "id": "github",
                "label": "Continue with GitHub",
                "configured": avail["github"],
                "hint": None if avail["github"] else "Configure in .env (GITHUB_CLIENT_ID)",
            },
        ],
    }


@router.get("/login/{provider}")
async def oauth_login(
    provider: str,
    request: Request,
    next_path: str = Query(default="/lab", alias="next"),
):
    """Redirect browser to Google or GitHub OAuth2 authorization consent screen."""
    clean = provider.strip().lower()
    if clean not in {"google", "github"}:
        raise HTTPException(status_code=404, detail=f"Unsupported OAuth2 provider '{provider}'.")

    avail = provider_availability()
    if not avail.get(clean):
        raise HTTPException(
            status_code=400,
            detail=(
                f"OAuth2 provider '{clean}' is not configured in .env. "
                "Use /api/v1/auth/dev-login in local development or set client credentials."
            ),
        )

    oauth = oauth_mod.get_oauth_registry()
    client = oauth.create_client(clean)
    if client is None:
        raise HTTPException(status_code=400, detail=f"OAuth2 client '{clean}' unavailable.")

    safe_next = (
        next_path if next_path.startswith("/") and not next_path.startswith("//") else "/lab"
    )
    request.session["oauth_next"] = safe_next
    redirect_uri = str(request.url_for("oauth_callback", provider=clean))
    return await client.authorize_redirect(request, redirect_uri)


async def _extract_oauth_identity(
    provider: str, client: Any, token: dict[str, Any]
) -> tuple[str, str, str, str | None]:
    if provider == "google":
        userinfo = token.get("userinfo")
        if not isinstance(userinfo, dict):
            resp = await client.get("userinfo", token=token)
            if resp.status_code >= 400:
                resp.raise_for_status()
            userinfo = resp.json()
        email = str(userinfo.get("email", "")).strip().lower()
        name = str(userinfo.get("name", "") or email.split("@", 1)[0]).strip()
        sub = str(userinfo.get("sub", email)).strip()
        picture = str(userinfo.get("picture", "")).strip() or None
        if not email:
            raise HTTPException(status_code=400, detail="Google OAuth did not return an email.")
        return email, name, sub, picture

    user_resp = await client.get("user", token=token)
    if user_resp.status_code >= 400:
        user_resp.raise_for_status()
    profile = user_resp.json()
    sub = str(profile.get("id", "")).strip()
    name = str(profile.get("name") or profile.get("login") or "GitHub Trader").strip()
    avatar = str(profile.get("avatar_url") or "").strip() or None
    email = str(profile.get("email") or "").strip().lower()
    if not email:
        emails_resp = await client.get("user/emails", token=token)
        if emails_resp.status_code < 400:
            entries = emails_resp.json()
            if isinstance(entries, list):
                primary = next(
                    (
                        item
                        for item in entries
                        if isinstance(item, dict) and item.get("primary") and item.get("verified")
                    ),
                    None,
                )
                fallback = next(
                    (item for item in entries if isinstance(item, dict) and item.get("email")),
                    None,
                )
                chosen = primary or fallback
                if chosen:
                    email = str(chosen.get("email", "")).strip().lower()
    if not email:
        raise HTTPException(
            status_code=400, detail="GitHub OAuth did not provide an email address."
        )
    return email, name, sub or email, avatar


@router.get("/callback/{provider}", name="oauth_callback")
async def oauth_callback(
    provider: str,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(db_session)],
    format_mode: str = Query(default="redirect", alias="format"),
):
    """Handle Google/GitHub OAuth2 callback, persist user, and issue signed session cookie."""
    clean = provider.strip().lower()
    if clean not in {"google", "github"}:
        raise HTTPException(status_code=404, detail=f"Unsupported OAuth2 provider '{provider}'.")

    avail = provider_availability()
    if not avail.get(clean):
        raise HTTPException(
            status_code=400,
            detail=f"OAuth2 provider '{clean}' is not configured in .env.",
        )

    oauth = oauth_mod.get_oauth_registry()
    client = oauth.create_client(clean)
    if client is None:
        raise HTTPException(status_code=400, detail=f"OAuth2 client '{clean}' unavailable.")

    token = await client.authorize_access_token(request)
    email, name, subject, avatar_url = await _extract_oauth_identity(clean, client, token)
    user = await _upsert_social_user(
        session,
        email=email,
        full_name=name,
        provider=clean,
        subject=subject,
        avatar_url=avatar_url,
    )
    request.session["user_id"] = user.id
    request.session["oauth_provider"] = clean
    next_path = str(request.session.pop("oauth_next", "/lab") or "/lab")

    if format_mode == "json" or "application/json" in request.headers.get("accept", "").lower():
        issued = _set_signed_auth_cookie(response, user)
        cli_token = await _issue_cli_token_for_user(session, user)
        return {**issued, "cli_token": cli_token, "user": _user_view(user)}

    target = f"{settings.app_public_url.rstrip('/')}{next_path}"
    redirect_resp = RedirectResponse(url=target, status_code=302)
    _set_signed_auth_cookie(redirect_resp, user)
    return redirect_resp


@router.post("/dev-login")
async def dev_login(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(db_session)],
    payload: DevLoginRequest | None = None,
):
    """Zero-config dev login issuing a signed cookie for Om Bhalodiya <local@quantloom.dev>."""
    if not _is_dev_mock_allowed():
        raise HTTPException(
            status_code=403,
            detail="Local dev-mock login is disabled (AUTH_DEV_MOCK=false).",
        )
    user = await _upsert_social_user(
        session,
        email="local@quantloom.dev",
        full_name="Om Bhalodiya",
        provider="dev_mock",
        subject="dev-local-om",
        avatar_url=None,
    )
    request.session["user_id"] = user.id
    request.session["oauth_provider"] = "dev_mock"
    issued = _set_signed_auth_cookie(response, user)
    cli_token = (
        await _issue_cli_token_for_user(session, user)
        if (payload and payload.issue_cli_token)
        else None
    )
    return {
        **issued,
        "cli_token": cli_token,
        "user": {
            **_user_view(user),
            "oauth_provider": user.oauth_provider,
            "avatar_url": user.avatar_url,
        },
    }


@router.get("/me")
async def oauth_me(
    request: Request,
    session: Annotated[AsyncSession, Depends(db_session)],
):
    """Return authenticated user profile from JWT cookie/bearer, API token, or signed session."""
    user_id: str | None = None
    try:
        await require_api_auth(request)
        raw_uid = getattr(request.state, "user_id", None)
        if raw_uid:
            user_id = str(raw_uid)
    except HTTPException:
        user_id = None

    if not user_id:
        sess_uid = request.session.get("user_id") if "session" in request.scope else None
        if sess_uid:
            user_id = str(sess_uid)

    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated.")

    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account unavailable.")

    return {
        "user": {
            **_user_view(user),
            "oauth_provider": user.oauth_provider,
            "avatar_url": user.avatar_url,
        }
    }


@router.post("/logout")
async def oauth_logout(request: Request, response: Response):
    """Revoke active session JWT, clear Starlette signed session, and expire session cookie."""
    auth = request.headers.get("authorization", "")
    raw = (
        auth[7:].strip() if auth.lower().startswith("bearer ") else request.cookies.get(COOKIE, "")
    )
    if raw and not raw.startswith("ql_"):
        with contextlib.suppress(HTTPException):
            decoded = await auth_session_store.verify_session_jwt(raw)
            await auth_session_store.revoke_jti(str(decoded["jti"]), int(decoded["exp"]))
    if "session" in request.scope:
        request.session.clear()
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax")
    return {"logged_out": True}


@router.get("/dev-verification-link")
async def dev_verification_link(email: str = Query(min_length=3, max_length=254)):
    """Expose local development verification URL when external SMTP is unconfigured."""
    if settings.environment.strip().lower() != "development" or not _is_dev_mock_allowed():
        raise HTTPException(status_code=404, detail="Not found.")
    link = pop_or_peek_dev_account_link(email, "verify")
    if not link:
        raise HTTPException(
            status_code=404, detail="No pending local verification link for this email."
        )
    return {"verification_url": link}

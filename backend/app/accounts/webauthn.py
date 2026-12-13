"""FIDO2 / WebAuthn Passkey registration and passwordless authentication routes."""

from __future__ import annotations

import asyncio
import base64
import time
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import urlparse

import webauthn
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from ..config import settings
from ..security import auth_session_store
from .audit import append_audit_event
from .models import User, UserPasskey
from .router import COOKIE, SCOPES, _user_view, db_session, require_user

router = APIRouter(tags=["passkeys"])
DbSession = Annotated[AsyncSession, Depends(db_session)]

_CHALLENGE_TTL_SECONDS = 300
_challenge_lock = asyncio.Lock()
_challenges: dict[str, tuple[bytes, str | None, str, float]] = {}


def _resolve_rp_and_origins(request: Request) -> tuple[str, list[str]]:
    origins: list[str] = []
    pub = settings.app_public_url.strip().rstrip("/")
    if pub:
        origins.append(pub)
    for cors in settings.resolved_cors_origins:
        clean = cors.strip().rstrip("/")
        if clean and clean != "*" and clean not in origins:
            origins.append(clean)
    req_origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if req_origin and req_origin in origins:
        parsed = urlparse(req_origin)
        host = parsed.hostname or "localhost"
        rp_id = "localhost" if host == "127.0.0.1" else host
        return rp_id, origins
    parsed = urlparse(pub or "http://localhost:3000")
    host = parsed.hostname or "localhost"
    rp_id = "localhost" if host == "127.0.0.1" else host
    if not origins:
        origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
    return rp_id, origins


async def _store_challenge(challenge: bytes, user_id: str | None, flow: str) -> str:
    cid = uuid.uuid4().hex
    now = time.monotonic()
    async with _challenge_lock:
        expired = [k for k, v in _challenges.items() if v[3] <= now]
        for k in expired:
            _challenges.pop(k, None)
        _challenges[cid] = (challenge, user_id, flow, now + _CHALLENGE_TTL_SECONDS)
    return cid


async def _pop_challenge(cid: str, expected_flow: str) -> tuple[bytes, str | None]:
    now = time.monotonic()
    async with _challenge_lock:
        entry = _challenges.pop(cid, None)
    if entry is None or entry[2] != expected_flow or entry[3] <= now:
        raise HTTPException(status_code=400, detail="Passkey challenge is missing or expired.")
    return entry[0], entry[1]


class PasskeyRegisterOptionsRequest(BaseModel):
    label: str = Field(default="Passkey", min_length=1, max_length=80)


class PasskeyRegisterVerifyRequest(BaseModel):
    challenge_id: str = Field(..., min_length=8, max_length=64)
    label: str = Field(default="Passkey", min_length=1, max_length=80)
    credential: dict[str, Any]


class PasskeyLoginOptionsRequest(BaseModel):
    email: EmailStr | None = None


class PasskeyLoginVerifyRequest(BaseModel):
    challenge_id: str = Field(..., min_length=8, max_length=64)
    credential: dict[str, Any]


@router.get("/api/account/passkeys")
async def list_passkeys(
    user_id: Annotated[str, Depends(require_user)],
    session: DbSession,
) -> list[dict[str, object]]:
    rows = (
        await session.scalars(
            select(UserPasskey)
            .where(UserPasskey.user_id == user_id)
            .order_by(UserPasskey.created_at.desc())
        )
    ).all()
    return [
        {
            "id": row.id,
            "label": row.label,
            "transports": row.transports,
            "created_at": row.created_at.isoformat(),
            "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
        }
        for row in rows
    ]


@router.post("/api/account/passkeys/register/options")
async def passkey_register_options(
    request: Request,
    payload: PasskeyRegisterOptionsRequest,
    user_id: Annotated[str, Depends(require_user)],
    session: DbSession,
) -> dict[str, Any]:
    _ = payload
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is unavailable.")

    existing = (
        await session.scalars(select(UserPasskey).where(UserPasskey.user_id == user_id))
    ).all()
    exclude = [
        PublicKeyCredentialDescriptor(id=webauthn.base64url_to_bytes(row.credential_id))
        for row in existing
    ]
    rp_id, _origins = _resolve_rp_and_origins(request)
    options = webauthn.generate_registration_options(
        rp_id=rp_id,
        rp_name="QuantLoom",
        user_id=user.id.encode("utf-8"),
        user_name=user.email,
        user_display_name=user.full_name,
        exclude_credentials=exclude,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
    )
    cid = await _store_challenge(options.challenge, user.id, "register")
    return {"challenge_id": cid, "options": webauthn.options_to_json(options)}


@router.post("/api/account/passkeys/register/verify", status_code=201)
async def passkey_register_verify(
    request: Request,
    payload: PasskeyRegisterVerifyRequest,
    user_id: Annotated[str, Depends(require_user)],
    session: DbSession,
) -> dict[str, object]:
    challenge, bound_user = await _pop_challenge(payload.challenge_id, "register")
    if bound_user != user_id:
        raise HTTPException(status_code=403, detail="Passkey challenge does not match user.")

    rp_id, origins = _resolve_rp_and_origins(request)
    try:
        verified = webauthn.verify_registration_response(
            credential=payload.credential,
            expected_challenge=challenge,
            expected_rp_id=rp_id,
            expected_origin=origins,
            require_user_verification=False,
        )
    except (WebAuthnException, ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=f"Passkey registration failed: {exc}") from exc

    cred_b64 = bytes_to_base64url(verified.credential_id)
    dup = await session.scalar(select(UserPasskey).where(UserPasskey.credential_id == cred_b64))
    if dup is not None:
        raise HTTPException(status_code=409, detail="This passkey is already registered.")

    pub_b64 = base64.b64encode(verified.credential_public_key).decode("ascii")
    transports = payload.credential.get("response", {}).get("transports")
    clean_transports = (
        [str(t) for t in transports[:8]] if isinstance(transports, list) else []
    )

    row = UserPasskey(
        id=str(uuid.uuid4()),
        user_id=user_id,
        credential_id=cred_b64,
        public_key_b64=pub_b64,
        sign_count=int(verified.sign_count),
        label=payload.label.strip() or "Passkey",
        transports=clean_transports,
    )
    session.add(row)
    await append_audit_event(
        session,
        "AUTH_PASSKEY_REGISTERED",
        actor_user_id=user_id,
        target_type="user_passkey",
        target_id=row.id,
        details={"label": row.label},
    )
    await session.commit()
    return {
        "id": row.id,
        "label": row.label,
        "transports": row.transports,
        "created_at": row.created_at.isoformat(),
    }


@router.delete("/api/account/passkeys/{passkey_id}")
async def delete_passkey(
    passkey_id: str,
    user_id: Annotated[str, Depends(require_user)],
    session: DbSession,
) -> dict[str, bool]:
    row = await session.scalar(
        select(UserPasskey).where(UserPasskey.id == passkey_id, UserPasskey.user_id == user_id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Passkey not found.")
    await session.delete(row)
    await append_audit_event(
        session,
        "AUTH_PASSKEY_REVOKED",
        actor_user_id=user_id,
        target_type="user_passkey",
        target_id=passkey_id,
    )
    await session.commit()
    return {"deleted": True}


@router.post("/api/auth/passkeys/login/options")
async def passkey_login_options(
    request: Request,
    payload: PasskeyLoginOptionsRequest,
    session: DbSession,
) -> dict[str, Any]:
    allow_creds: list[PublicKeyCredentialDescriptor] | None = None
    target_uid: str | None = None
    if payload.email:
        user = await session.scalar(
            select(User).where(User.email == str(payload.email).lower().strip())
        )
        if user is not None and user.is_active:
            target_uid = user.id
            keys = (
                await session.scalars(select(UserPasskey).where(UserPasskey.user_id == user.id))
            ).all()
            allow_creds = [
                PublicKeyCredentialDescriptor(id=webauthn.base64url_to_bytes(k.credential_id))
                for k in keys
            ]

    rp_id, _origins = _resolve_rp_and_origins(request)
    options = webauthn.generate_authentication_options(
        rp_id=rp_id,
        allow_credentials=allow_creds,
        user_verification=UserVerificationRequirement.PREFERRED,
    )
    cid = await _store_challenge(options.challenge, target_uid, "login")
    return {"challenge_id": cid, "options": webauthn.options_to_json(options)}


@router.post("/api/auth/passkeys/login/verify")
async def passkey_login_verify(
    request: Request,
    payload: PasskeyLoginVerifyRequest,
    response: Response,
    session: DbSession,
) -> dict[str, Any]:
    challenge, expected_uid = await _pop_challenge(payload.challenge_id, "login")
    raw_id = str(payload.credential.get("id") or payload.credential.get("rawId") or "").strip()
    if not raw_id:
        raise HTTPException(status_code=400, detail="Missing passkey credential id.")

    key_row = await session.scalar(select(UserPasskey).where(UserPasskey.credential_id == raw_id))
    if key_row is None or (expected_uid is not None and key_row.user_id != expected_uid):
        raise HTTPException(status_code=401, detail="Unrecognized passkey credential.")

    user = await session.get(User, key_row.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled or unavailable.")

    rp_id, origins = _resolve_rp_and_origins(request)
    try:
        verified = webauthn.verify_authentication_response(
            credential=payload.credential,
            expected_challenge=challenge,
            expected_rp_id=rp_id,
            expected_origin=origins,
            credential_public_key=base64.b64decode(key_row.public_key_b64),
            credential_current_sign_count=int(key_row.sign_count),
            require_user_verification=False,
        )
    except (WebAuthnException, ValueError, TypeError) as exc:
        raise HTTPException(status_code=401, detail=f"Passkey verification failed: {exc}") from exc

    key_row.sign_count = int(verified.new_sign_count)
    key_row.last_used_at = datetime.now(UTC)
    await append_audit_event(
        session,
        "AUTH_PASSKEY_LOGIN",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        details={"passkey_id": key_row.id},
    )
    await session.commit()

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
        secure=settings.environment.lower() == "production",
        samesite="lax",
        max_age=issued["expires_in"],
        path="/",
    )
    return {**issued, "user": _user_view(user)}

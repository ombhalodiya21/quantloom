from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

import jwt
from fastapi import HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .config import settings
from .risk.models import AuthRevokedToken

_EPHEMERAL_JWT_SECRET = secrets.token_bytes(32)
STEP_UP_HEADER = "x-quantloom-step-up"
ALT_STEP_UP_HEADER = "x-step-up-token"

VALID_STEP_UP_ACTIONS = frozenset(
    {
        "live_strategy_start",
        "live_order",
        "flatten_all",
        "vault_update",
        "vault_export",
        "reconcile_sync",
        "kotak_reauth",
        "gdpr_delete",
        "*",
    }
)


@lru_cache(maxsize=16)
def _derive_signing_bytes(material: str) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256",
        material.encode("utf-8"),
        b"quantloom-jwt-signing-kdf-v1",
        200_000,
        dklen=32,
    )


def hash_credential_token(raw: str) -> str:
    """Derive a computationally strengthened hexadecimal digest for bearer/reset tokens."""
    return hashlib.pbkdf2_hmac(
        "sha256",
        raw.encode("utf-8"),
        b"quantloom-token-hash-v1",
        100_000,
    ).hex()


def _get_jwt_signing_key() -> bytes:
    explicit = settings.jwt_secret_key.strip()
    if explicit:
        return _derive_signing_bytes(f"explicit:{explicit}")
    seed = settings.quantloom_api_token.strip() or settings.master_encryption_key.strip()
    if seed:
        return _derive_signing_bytes(f"seed:{seed}")
    return _EPHEMERAL_JWT_SECRET


class AuthSessionStore:
    """Tracks revoked JWT session IDs (JTIs) and single-use step-up confirmation nonces."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._revoked_jtis: dict[str, int] = {}
        self._step_up_nonces: dict[str, tuple[int, str]] = {}
        self._session_factory: async_sessionmaker[AsyncSession] | None = None

    def bind_session_factory(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    def _prune_locked(self, now_epoch: int) -> None:
        expired_jtis = [jti for jti, exp in self._revoked_jtis.items() if exp <= now_epoch]
        for jti in expired_jtis:
            self._revoked_jtis.pop(jti, None)
        expired_nonces = [
            nonce for nonce, (exp, _act) in self._step_up_nonces.items() if exp <= now_epoch
        ]
        for nonce in expired_nonces:
            self._step_up_nonces.pop(nonce, None)

    def reset(self) -> None:
        self._revoked_jtis.clear()
        self._step_up_nonces.clear()

    def issue_session(
        self,
        *,
        ttl_seconds: int | None = None,
        scope: str = "operator",
        subject: str = "operator",
        auth_version: int = 0,
        scopes: list[str] | None = None,
    ) -> dict[str, Any]:
        ttl = ttl_seconds if ttl_seconds is not None else settings.jwt_session_ttl_seconds
        ttl = max(1, min(int(ttl), 86400))
        now = int(time.time())
        exp = now + ttl
        jti = uuid.uuid4().hex
        payload = {
            "sub": subject,
            "scope": scope,
            "type": "session",
            "account": subject != "operator",
            "auth_version": auth_version,
            "scopes": scopes
            or (["read", "backtest", "paper", "live"] if subject != "operator" else []),
            "jti": jti,
            "iat": now,
            "exp": exp,
        }
        token = jwt.encode(payload, _get_jwt_signing_key(), algorithm="HS256")
        return {
            "access_token": token,
            "token_type": "bearer",
            "jti": jti,
            "expires_in": ttl,
            "expires_at": datetime.fromtimestamp(exp, tz=UTC).isoformat(),
        }

    async def revoke_jti(self, jti: str, exp_epoch: int) -> None:
        now = int(time.time())
        async with self._lock:
            self._prune_locked(now)
            self._revoked_jtis[jti] = max(exp_epoch, now + 60)

        if self._session_factory is not None:
            try:
                async with self._session_factory() as session:
                    await session.execute(
                        delete(AuthRevokedToken).where(
                            AuthRevokedToken.expires_at <= datetime.fromtimestamp(now, tz=UTC)
                        )
                    )
                    existing = await session.get(AuthRevokedToken, jti)
                    if existing is None:
                        session.add(
                            AuthRevokedToken(
                                jti=jti,
                                expires_at=datetime.fromtimestamp(max(exp_epoch, now + 60), tz=UTC),
                            )
                        )
                    await session.commit()
            except Exception:
                # In-memory blocklist already captured jti if DB not yet initialized
                pass

    async def is_jti_revoked(self, jti: str) -> bool:
        now = int(time.time())
        async with self._lock:
            self._prune_locked(now)
            if jti in self._revoked_jtis:
                return True

        if self._session_factory is not None:
            try:
                async with self._session_factory() as session:
                    row = await session.get(AuthRevokedToken, jti)
                    if row is not None:
                        exp_epoch = int(row.expires_at.timestamp())
                        async with self._lock:
                            self._revoked_jtis[jti] = exp_epoch
                        return True
            except Exception:
                pass
        return False

    async def verify_session_jwt(self, token: str) -> dict[str, Any]:
        try:
            decoded = jwt.decode(
                token,
                _get_jwt_signing_key(),
                algorithms=["HS256"],
                options={"require": ["exp", "jti", "type", "sub"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(status_code=401, detail="Session JWT has expired.") from exc
        except jwt.InvalidTokenError as exc:
            raise HTTPException(status_code=401, detail="Invalid session JWT.") from exc

        if decoded.get("type") != "session":
            raise HTTPException(status_code=401, detail="Invalid token type for session auth.")

        jti = str(decoded.get("jti", ""))
        if not jti or await self.is_jti_revoked(jti):
            raise HTTPException(status_code=401, detail="Session JWT has been revoked.")

        return dict(decoded)

    async def issue_step_up(
        self,
        *,
        action: str,
        ttl_seconds: int | None = None,
    ) -> dict[str, Any]:
        clean_action = action.strip()
        if clean_action not in VALID_STEP_UP_ACTIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported step-up action '{clean_action}'.",
            )
        ttl = ttl_seconds if ttl_seconds is not None else settings.step_up_ttl_seconds
        ttl = max(1, min(int(ttl), 600))
        now = int(time.time())
        exp = now + ttl
        nonce = uuid.uuid4().hex
        payload = {
            "sub": "operator",
            "type": "step_up",
            "action": clean_action,
            "nonce": nonce,
            "iat": now,
            "exp": exp,
        }
        async with self._lock:
            self._prune_locked(now)
            self._step_up_nonces[nonce] = (exp, clean_action)

        token = jwt.encode(payload, _get_jwt_signing_key(), algorithm="HS256")
        return {
            "step_up_token": token,
            "action": clean_action,
            "nonce": nonce,
            "expires_in": ttl,
            "expires_at": datetime.fromtimestamp(exp, tz=UTC).isoformat(),
        }

    async def consume_step_up_token(
        self, raw_token: str, *, expected_action: str
    ) -> dict[str, Any]:
        cleaned = raw_token.strip()
        if not cleaned:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Explicit step-up confirmation ({STEP_UP_HEADER}) is required "
                    f"for '{expected_action}'."
                ),
            )

        try:
            decoded = jwt.decode(
                cleaned,
                _get_jwt_signing_key(),
                algorithms=["HS256"],
                options={"require": ["exp", "nonce", "type", "action"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(
                status_code=403, detail="Step-up confirmation token has expired."
            ) from exc
        except jwt.InvalidTokenError as exc:
            raise HTTPException(
                status_code=403, detail="Invalid step-up confirmation token."
            ) from exc

        if decoded.get("type") != "step_up":
            raise HTTPException(status_code=403, detail="Token is not a step-up confirmation.")

        token_action = str(decoded.get("action", ""))
        if token_action not in {expected_action, "*"}:
            raise HTTPException(
                status_code=403,
                detail=f"Step-up token scoped for '{token_action}', expected '{expected_action}'.",
            )

        nonce = str(decoded.get("nonce", ""))
        now = int(time.time())
        async with self._lock:
            self._prune_locked(now)
            record = self._step_up_nonces.pop(nonce, None)

        if record is None or record[0] <= now:
            raise HTTPException(
                status_code=403,
                detail="Step-up confirmation nonce is missing, expired, or already used.",
            )
        return dict(decoded)


auth_session_store = AuthSessionStore()


class SlidingWindowRateLimiter:
    """Async per-client sliding-window HTTP rate limiter."""

    def __init__(self, *, max_requests: int = 60, window_seconds: float = 60.0) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1.0, float(window_seconds))
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        async with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])))
                raise HTTPException(
                    status_code=429,
                    detail="Rate limit exceeded for protected trading endpoint.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

    def reset(self) -> None:
        self._buckets.clear()


def _extract_request_token(request: Request) -> str:
    auth_header = request.headers.get("authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return request.headers.get("x-api-key", "").strip()


def extract_step_up_token(request: Request) -> str:
    return (
        request.headers.get(STEP_UP_HEADER, "").strip()
        or request.headers.get(ALT_STEP_UP_HEADER, "").strip()
    )


async def verify_bootstrap_token(provided: str) -> None:
    """Verify bootstrap QUANTLOOM_API_TOKEN when configured."""
    expected = settings.quantloom_api_token.strip()
    if not expected:
        return
    if not provided or not hmac.compare_digest(provided.strip(), expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing bootstrap QuantLoom API token.",
        )


async def require_api_auth(request: Request) -> None:
    """Verify bootstrap QUANTLOOM_API_TOKEN or a valid unrevoked short-lived session JWT."""
    expected = settings.quantloom_api_token.strip()
    provided = _extract_request_token(request) or request.cookies.get("quantloom_session", "")

    if provided:
        if expected and hmac.compare_digest(provided, expected):
            request.state.auth_method = "bootstrap"
            return
        if provided.startswith("ql_"):
            factory = getattr(request.app.state, "paper_session_factory", None)
            if factory is None:
                raise HTTPException(status_code=503, detail="Account storage is unavailable.")
            from sqlalchemy import select

            from .accounts.models import ApiToken, User

            async with factory() as session:
                row = await session.scalar(select(ApiToken).where(ApiToken.prefix == provided[:15]))
                now = datetime.now(UTC)
                if (
                    row is None
                    or row.revoked_at is not None
                    or not hmac.compare_digest(
                        row.token_hash, hash_credential_token(provided)
                    )
                ):
                    raise HTTPException(status_code=401, detail="Invalid API token.")
                if row.expires_at is not None and row.expires_at.replace(tzinfo=UTC) <= now:
                    raise HTTPException(status_code=401, detail="API token has expired.")
                user = await session.get(User, row.user_id)
                if user is None or not user.is_active:
                    raise HTTPException(status_code=401, detail="Account is unavailable.")
                row.last_used_at = now
                await session.commit()
                scopes = set(row.scopes)
                request.state.user_id = user.id
                request.state.auth_scopes = scopes
                request.state.auth_method = "api_token"
        else:
            decoded = await auth_session_store.verify_session_jwt(provided)
            if decoded.get("account"):
                factory = getattr(request.app.state, "paper_session_factory", None)
                if factory is None:
                    raise HTTPException(status_code=503, detail="Account storage is unavailable.")
                from .accounts.models import User

                async with factory() as session:
                    user = await session.get(User, str(decoded.get("sub", "")))
                    if (
                        user is None
                        or not user.is_active
                        or user.auth_version != int(decoded.get("auth_version", -1))
                    ):
                        raise HTTPException(
                            status_code=401, detail="Account session has been revoked."
                        )
                scopes = set(decoded.get("scopes", []))
                request.state.user_id = user.id
                request.state.auth_scopes = scopes
                request.state.auth_method = "account_session"
            else:
                request.state.auth_method = "operator_session"
        if getattr(request.state, "user_id", None):
            path = request.url.path
            method = request.method.upper()
            if (
                path.startswith("/api/projects")
                or path.startswith("/api/orgs")
                or path.startswith("/api/onboarding/checklist")
            ):
                required = "read" if method == "GET" else "backtest"
            elif path.startswith("/api/resources/cache/cleanup"):
                required = "backtest"
            elif any(
                part in path for part in ("/live", "/brokers", "/vault", "kill-switch", "reconcile")
            ):
                required = "live"
            elif "/paper" in path:
                required = "paper"
            elif "/backtest" in path:
                required = "backtest"
            else:
                required = "read"
            if required not in getattr(request.state, "auth_scopes", set()):
                raise HTTPException(
                    status_code=403, detail=f"API token requires the '{required}' scope."
                )
        return

    if not expected:
        return

    raise HTTPException(
        status_code=401,
        detail="Invalid or missing QuantLoom API token or session JWT.",
    )


async def require_verified_email(request: Request) -> None:
    """Require active, verified account email for sensitive account capabilities."""
    await require_api_auth(request)
    user_id = getattr(request.state, "user_id", None)
    auth_method = getattr(request.state, "auth_method", "operator_session")
    if not user_id or auth_method in {"bootstrap", "operator_session"}:
        return
    factory = getattr(request.app.state, "paper_session_factory", None)
    if factory is None:
        raise HTTPException(status_code=503, detail="Account storage is unavailable.")
    from .accounts.models import User

    async with factory() as session:
        user = await session.get(User, str(user_id))
        if user is None or not user.is_active:
            raise HTTPException(status_code=401, detail="Account is unavailable.")
        if not user.email_verified:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "EMAIL_NOT_VERIFIED",
                    "detail": "Verify your email to access this feature.",
                },
            )


def require_step_up(action: str) -> Callable[[Request], Awaitable[None]]:
    """FastAPI dependency enforcing single-use step-up confirmation on high-risk endpoints."""

    async def _dependency(request: Request) -> None:
        raw_step_up = extract_step_up_token(request)
        await auth_session_store.consume_step_up_token(raw_step_up, expected_action=action)

    return _dependency


def _client_key(request: Request, scope: str) -> str:
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return f"{scope}:user:{user_id}"
    host = request.client.host if request.client else "unknown"
    return f"{scope}:ip:{host}"


def slowapi_user_or_ip_key(request: Request) -> str:
    """Rate-limit key favoring authenticated user_id over client IP."""
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return f"user:{user_id}"
    return f"ip:{get_remote_address(request)}"


limiter = Limiter(key_func=slowapi_user_or_ip_key)


async def rate_limit_exceeded_handler(_request: Request, exc: Exception) -> JSONResponse:
    detail = getattr(exc, "detail", "Rate limit exceeded.")
    return JSONResponse(
        status_code=429,
        content={"detail": f"Rate limit exceeded ({detail})."},
        headers={"Retry-After": "60"},
    )


async def record_user_api_usage(
    session_factory: async_sessionmaker[AsyncSession] | None,
    user_id: str,
) -> None:
    """Increment per-user daily API request counter cleanly without breaking requests."""
    if session_factory is None or not user_id:
        return
    from .accounts.models import ApiUsageCounter

    today = datetime.now(UTC).date().isoformat()
    try:
        async with session_factory() as session:
            row = await session.scalar(
                select(ApiUsageCounter).where(
                    ApiUsageCounter.user_id == user_id,
                    ApiUsageCounter.usage_date == today,
                )
            )
            if row is None:
                session.add(
                    ApiUsageCounter(
                        id=uuid.uuid4().hex,
                        user_id=user_id,
                        usage_date=today,
                        request_count=1,
                    )
                )
            else:
                row.request_count += 1
            await session.commit()
    except Exception:
        return


async def get_user_daily_usage(session: AsyncSession, user_id: str) -> int:
    from .accounts.models import ApiUsageCounter

    today = datetime.now(UTC).date().isoformat()
    row = await session.scalar(
        select(ApiUsageCounter).where(
            ApiUsageCounter.user_id == user_id,
            ApiUsageCounter.usage_date == today,
        )
    )
    return int(row.request_count) if row is not None else 0


broker_api_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.broker_api_rate_limit_per_min,
    window_seconds=60.0,
)
kill_switch_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.kill_switch_rate_limit_per_min,
    window_seconds=60.0,
)
step_up_rate_limiter = SlidingWindowRateLimiter(
    max_requests=max(60, settings.broker_api_rate_limit_per_min),
    window_seconds=60.0,
)


async def enforce_broker_rate_limit(request: Request) -> None:
    await broker_api_rate_limiter.check(_client_key(request, "brokers"))


async def enforce_kill_switch_rate_limit(request: Request) -> None:
    await kill_switch_rate_limiter.check(_client_key(request, "kill_switch"))


async def enforce_step_up_rate_limit(request: Request) -> None:
    await step_up_rate_limiter.check(_client_key(request, "step_up"))


async def verify_websocket_security(websocket: WebSocket) -> bool:
    """Verify WebSocket Origin allow-list and optional QUANTLOOM_API_TOKEN or session JWT."""
    origin = (websocket.headers.get("origin") or "").strip().rstrip("/")
    allowed_origins = {o.strip().rstrip("/") for o in settings.resolved_cors_origins if o.strip()}
    if origin and allowed_origins and origin not in allowed_origins and "*" not in allowed_origins:
        await websocket.close(code=1008)
        return False

    expected = settings.quantloom_api_token.strip()
    auth_header = (websocket.headers.get("authorization") or "").strip()
    bearer = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
    provided = (
        websocket.query_params.get("token", "").strip()
        or websocket.headers.get("x-api-key", "").strip()
        or bearer
    )
    if provided:
        if expected and hmac.compare_digest(provided, expected):
            return True
        try:
            await auth_session_store.verify_session_jwt(provided)
            return True
        except HTTPException:
            await websocket.close(code=1008)
            return False

    if expected:
        await websocket.close(code=1008)
        return False

    return True

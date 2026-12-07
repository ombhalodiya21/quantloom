"""Authlib OAuth2 client registry and Starlette SessionMiddleware configuration."""

from __future__ import annotations

import logging
import secrets
from functools import lru_cache

from authlib.integrations.starlette_client import OAuth

from ..config import settings

logger = logging.getLogger("quantloom.auth.oauth")
_EPHEMERAL_SESSION_SECRET = secrets.token_urlsafe(48)


def resolve_session_secret_key() -> str:
    """Resolve Starlette SessionMiddleware secret key with safe local dev fallback."""
    explicit = settings.session_secret_key.strip()
    if explicit:
        return explicit
    env_name = settings.environment.strip().lower()
    if env_name in {"development", "dev", "test", "testing", "local"}:
        logger.warning(
            "SESSION_SECRET_KEY is unset; using an ephemeral dev SessionMiddleware secret."
        )
        return _EPHEMERAL_SESSION_SECRET
    # Production fallback derives from explicit server secret if available, else ephemeral
    seed = settings.jwt_secret_key.strip() or settings.master_encryption_key.strip()
    if seed:
        return f"ql-session:{seed}"
    logger.warning("SESSION_SECRET_KEY is unset; using ephemeral process SessionMiddleware key.")
    return _EPHEMERAL_SESSION_SECRET


@lru_cache(maxsize=4)
def build_oauth_registry(
    google_client_id: str,
    google_client_secret: str,
    github_client_id: str,
    github_client_secret: str,
) -> OAuth:
    """Create and configure Authlib Starlette OAuth2 clients for Google and GitHub."""
    oauth = OAuth()
    if google_client_id and google_client_secret:
        oauth.register(
            name="google",
            client_id=google_client_id,
            client_secret=google_client_secret,
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )
    if github_client_id and github_client_secret:
        oauth.register(
            name="github",
            client_id=github_client_id,
            client_secret=github_client_secret,
            access_token_url="https://github.com/login/oauth/access_token",
            authorize_url="https://github.com/login/oauth/authorize",
            api_base_url="https://api.github.com/",
            client_kwargs={"scope": "read:user user:email"},
        )
    return oauth


def get_oauth_registry() -> OAuth:
    return build_oauth_registry(
        settings.google_client_id.strip(),
        settings.google_client_secret.strip(),
        settings.github_client_id.strip(),
        settings.github_client_secret.strip(),
    )


def provider_availability() -> dict[str, bool]:
    google_ready = bool(
        settings.google_client_id.strip() and settings.google_client_secret.strip()
    )
    github_ready = bool(
        settings.github_client_id.strip() and settings.github_client_secret.strip()
    )
    dev_mock_ready = bool(settings.auth_dev_mock or (not google_ready and not github_ready))
    return {
        "google": google_ready,
        "github": github_ready,
        "dev_mock": dev_mock_ready,
    }

"""OAuth2 authentication (Authlib + Starlette SessionMiddleware) and local dev mock auth."""

from .oauth import build_oauth_registry, resolve_session_secret_key
from .router import router

__all__ = ["build_oauth_registry", "resolve_session_secret_key", "router"]

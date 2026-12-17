"""QuantLoom v2.0 runtime configuration (dual-deploy mode contract)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

QuantLoomMode = Literal["local", "public"]

APP_VERSION = "2.0.0-alpha.1"


class Settings(BaseSettings):
    """Environment-backed settings validated by Pydantic Settings.

    Environment variables use the ``QUANTLOOM_`` prefix, e.g.
    ``QUANTLOOM_MODE=local|public`` and ``QUANTLOOM_DATA_DIR=data``.
    """

    model_config = SettingsConfigDict(
        env_prefix="QUANTLOOM_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        validate_assignment=True,
    )

    app_name: str = "QuantLoom"
    version: str = APP_VERSION
    mode: QuantLoomMode = "local"
    data_dir: Path = Path("data")
    host: str = "127.0.0.1"
    port: int = 8000
    broker_execution_enabled: bool = True

    @model_validator(mode="after")
    def _enforce_public_mode_guardrails(self) -> Settings:
        if self.mode == "public":
            # Public deployments are read-only end users: broker execution is always disabled.
            # Use object.__setattr__ to avoid recursion under validate_assignment.
            object.__setattr__(self, "broker_execution_enabled", False)
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings instance."""
    return Settings()

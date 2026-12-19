"""QuantLoom v3.0 runtime configuration (dual-deploy mode contract)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

QuantLoomMode = Literal["local", "public"]

APP_VERSION = "3.0.0"


class Settings(BaseSettings):
    """Environment-backed settings validated by Pydantic Settings.

    Environment variables use the ``QUANTLOOM_`` prefix, e.g.
    ``QUANTLOOM_MODE=local|public`` and ``QUANTLOOM_DATA_DIR=data``.

    Optional Cloudflare R2 credentials are read from the ``R2_*`` variables
    shown in ``.env.example`` (the ``QUANTLOOM_R2_*`` aliases are also accepted)
    and always default to ``None``.

    ``SEC_USER_AGENT`` defaults to a descriptive EDGAR-compliant identifier,
    while optional Tier 2 BYO-API keys (``FRED_API_KEY``, ``FINNHUB_API_KEY``,
    ``EODHD_API_KEY``) default to ``None``.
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

    # Requested broker-execution flag for local mode; public mode always forces
    # the derived ``broker_execution_enabled`` property to False.
    broker_execution_requested: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "QUANTLOOM_BROKER_EXECUTION_ENABLED",
            "broker_execution_enabled",
            "broker_execution_requested",
        ),
    )

    # Optional Cloudflare R2 credentials (never required, default None).
    r2_account_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "R2_ACCOUNT_ID", "QUANTLOOM_R2_ACCOUNT_ID", "r2_account_id"
        ),
    )
    r2_access_key_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "R2_ACCESS_KEY_ID", "QUANTLOOM_R2_ACCESS_KEY_ID", "r2_access_key_id"
        ),
    )
    r2_secret_access_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices(
            "R2_SECRET_ACCESS_KEY",
            "QUANTLOOM_R2_SECRET_ACCESS_KEY",
            "r2_secret_access_key",
        ),
    )
    r2_bucket: str | None = Field(
        default=None,
        validation_alias=AliasChoices("R2_BUCKET", "QUANTLOOM_R2_BUCKET", "r2_bucket"),
    )

    # SEC EDGAR requires a descriptive User-Agent with contact information.
    sec_user_agent: str = Field(
        default="QuantLoom/3.0 (local-research@quantloom.local)",
        validation_alias=AliasChoices(
            "SEC_USER_AGENT", "QUANTLOOM_SEC_USER_AGENT", "sec_user_agent"
        ),
    )

    # NSE archive RSS hosts reject bare bot identifiers and expect a
    # browser-style User-Agent; SEC EDGAR keeps the descriptive UA above.
    rss_user_agent: str = Field(
        default=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        validation_alias=AliasChoices(
            "RSS_USER_AGENT", "QUANTLOOM_RSS_USER_AGENT", "rss_user_agent"
        ),
    )

    # Optional Tier 2 BYO-API keys (never required, default None).
    fred_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices(
            "FRED_API_KEY", "QUANTLOOM_FRED_API_KEY", "fred_api_key"
        ),
    )
    finnhub_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices(
            "FINNHUB_API_KEY", "QUANTLOOM_FINNHUB_API_KEY", "finnhub_api_key"
        ),
    )
    eodhd_api_key: str | None = Field(
        default=None,
        repr=False,
        validation_alias=AliasChoices(
            "EODHD_API_KEY", "QUANTLOOM_EODHD_API_KEY", "eodhd_api_key"
        ),
    )

    @property
    def user_db_enabled(self) -> bool:
        """Server-side SQLite user state exists only in local mode.

        In public mode visitor state lives in browser IndexedDB (Dexie).
        """
        return self.mode == "local"

    @property
    def broker_execution_enabled(self) -> bool:
        """Broker execution is always disabled in public mode."""
        return self.mode == "local" and self.broker_execution_requested

    @broker_execution_enabled.setter
    def broker_execution_enabled(self, value: bool) -> None:
        # Keep assignment compatibility with older callers; public mode still
        # derives False from the property regardless of the stored request.
        self.broker_execution_requested = bool(value)

    @property
    def r2_enabled(self) -> bool:
        """True only when a complete Cloudflare R2 credential set is configured."""
        return all(
            bool(value)
            for value in (
                self.r2_account_id,
                self.r2_access_key_id,
                self.r2_secret_access_key,
                self.r2_bucket,
            )
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings instance."""
    return Settings()

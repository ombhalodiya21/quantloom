from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_async_database_url(raw_url: str) -> str:
    """Normalize SQLite and PostgreSQL URLs to SQLAlchemy async driver schemes."""
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("Database URL cannot be empty.")

    if cleaned.startswith("postgresql+asyncpg://") or cleaned.startswith("sqlite+aiosqlite://"):
        return cleaned
    if cleaned.startswith("postgres://"):
        return "postgresql+asyncpg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql+"):
        scheme, rest = cleaned.split("://", 1)
        _ = scheme
        return f"postgresql+asyncpg://{rest}"
    if cleaned.startswith("postgresql://"):
        return "postgresql+asyncpg://" + cleaned[len("postgresql://") :]
    if cleaned.startswith("sqlite:///"):
        return "sqlite+aiosqlite:///" + cleaned[len("sqlite:///") :]
    if cleaned.startswith("sqlite://"):
        return "sqlite+aiosqlite://" + cleaned[len("sqlite://") :]

    raise ValueError(
        f"Unsupported database URL scheme '{cleaned.split('://', 1)[0]}'; "
        "expected sqlite(+aiosqlite):// or postgresql(+asyncpg)://."
    )


def to_libpq_database_url(raw_url: str) -> str:
    """Strip SQLAlchemy driver suffixes (+asyncpg) for libpq CLI tools (pg_dump/pg_restore)."""
    cleaned = raw_url.strip()
    if cleaned.startswith("postgresql+") and "://" in cleaned:
        _, rest = cleaned.split("://", 1)
        return f"postgresql://{rest}"
    if cleaned.startswith("postgres://"):
        return "postgresql://" + cleaned[len("postgres://") :]
    return cleaned


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    environment: str = Field(default="development")
    engine_name: str = Field(default="quantloom-core")
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # Optional BYOK market data & paper/live trading credentials
    alpaca_api_key: str = Field(default="")
    alpaca_api_secret: str = Field(default="")
    finnhub_api_key: str = Field(default="")
    kotak_neo_consumer_key: str = Field(default="")
    kotak_neo_access_token: str = Field(default="")
    kotak_algo_id: str = Field(default="QL-ALGO-01")
    kotak_mpp_pct: float = Field(default=1.5)
    kotak_enforce_market_hours: bool = Field(default=False)
    kotak_mis_square_off_hhmm: str = Field(default="15:10")
    binance_api_key: str = Field(default="")
    binance_api_secret: str = Field(default="")
    binance_testnet_api_key: str = Field(default="")
    binance_testnet_api_secret: str = Field(default="")

    # Security & Risk Guardrails
    master_encryption_key: str = Field(default="")
    quantloom_api_token: str = Field(default="")
    jwt_secret_key: str = Field(default="")
    jwt_session_ttl_seconds: int = Field(default=900)
    session_secret_key: str = Field(default="")
    auth_dev_mock: bool = Field(default=True)
    google_client_id: str = Field(default="")
    google_client_secret: str = Field(default="")
    github_client_id: str = Field(default="")
    github_client_secret: str = Field(default="")
    telegram_bot_token: str = Field(default="")
    telegram_chat_id: str = Field(default="")
    auth_public_url: str = Field(default="http://localhost:3000")
    auth_smtp_host: str = Field(default="")
    auth_smtp_port: int = Field(default=587)
    auth_smtp_username: str = Field(default="")
    auth_smtp_password: str = Field(default="")
    auth_email_from: str = Field(default="QuantLoom <noreply@localhost>")
    smtp_host: str = Field(
        default="", validation_alias=AliasChoices("SMTP_HOST", "AUTH_SMTP_HOST")
    )
    smtp_port: int = Field(
        default=587, validation_alias=AliasChoices("SMTP_PORT", "AUTH_SMTP_PORT")
    )
    smtp_user: str = Field(
        default="", validation_alias=AliasChoices("SMTP_USER", "AUTH_SMTP_USERNAME")
    )
    smtp_password: str = Field(
        default="", validation_alias=AliasChoices("SMTP_PASSWORD", "AUTH_SMTP_PASSWORD")
    )
    smtp_from: str = Field(
        default="QuantLoom <noreply@localhost>",
        validation_alias=AliasChoices("SMTP_FROM", "AUTH_EMAIL_FROM"),
    )
    smtp_use_tls: bool = Field(default=True, validation_alias="SMTP_USE_TLS")
    app_public_url: str = Field(
        default="http://localhost:3000",
        validation_alias=AliasChoices("APP_PUBLIC_URL", "AUTH_PUBLIC_URL"),
    )
    quantloom_admin_name: str = Field(default="")
    quantloom_admin_email: str = Field(default="")
    quantloom_admin_password: str = Field(default="")
    step_up_ttl_seconds: int = Field(default=120)
    broker_api_rate_limit_per_min: int = Field(default=60)
    kill_switch_rate_limit_per_min: int = Field(default=30)
    public_ip_lookup_url: str = Field(default="https://api.ipify.org?format=json")
    sandbox_mode: str = Field(default="DEV_SUBPROCESS_MODE")
    strategy_runner_enabled: bool = Field(default=False)
    strategy_runner_image: str = Field(default="quantloom-strategy-runner:latest")

    # Ledger & risk persistence (DATABASE_URL takes precedence when set, e.g. PostgreSQL prod)
    database_url: str = Field(default="")
    paper_database_url: str = Field(default="sqlite+aiosqlite:///./quantloom_paper.db")

    # Optional BYOK free-tier AI Strategist LLM settings (Mode A)
    gemini_api_key: str = Field(default="")
    openrouter_api_key: str = Field(default="")
    ollama_base_url: str = Field(default="http://localhost:11434")
    llm_model: str = Field(default="gemini-2.0-flash")

    @property
    def resolved_database_url(self) -> str:
        raw = self.database_url.strip() or self.paper_database_url.strip()
        return normalize_async_database_url(raw)

    @property
    def resolved_sandbox_mode(self) -> str:
        if self.strategy_runner_enabled or self.sandbox_mode.strip().upper() == "CONTAINER":
            return "CONTAINER"
        return "DEV_SUBPROCESS_MODE"

    @property
    def resolved_cors_origins(self) -> list[str]:
        origins = list(self.cors_origins)
        if self.environment.strip().lower() != "production":
            if "http://localhost:3000" in origins and "http://127.0.0.1:3000" not in origins:
                origins.append("http://127.0.0.1:3000")
            if "http://127.0.0.1:3000" in origins and "http://localhost:3000" not in origins:
                origins.append("http://localhost:3000")
        return origins


settings = Settings()

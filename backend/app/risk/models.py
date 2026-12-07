from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..paper.models import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class EncryptedBrokerCredential(Base):
    __tablename__ = "encrypted_broker_credentials"

    broker_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    environment: Mapped[str] = mapped_column(String(16), default="testnet")
    encrypted_payload: Mapped[str] = mapped_column(Text)
    api_key_masked: Mapped[str] = mapped_column(String(64), default="")
    whitelisted_static_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    secondary_static_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
    )


class RiskConfig(Base):
    __tablename__ = "risk_configs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    max_order_qty: Mapped[float] = mapped_column(Float, default=1000.0)
    max_order_notional: Mapped[float] = mapped_column(Float, default=50000.0)
    max_daily_loss: Mapped[float] = mapped_column(Float, default=5000.0)
    max_orders_per_sec: Mapped[int] = mapped_column(Integer, default=5)
    max_orders_per_day: Mapped[int] = mapped_column(Integer, default=200)
    duplicate_debounce_seconds: Mapped[float] = mapped_column(Float, default=3.0)
    kill_switch_engaged: Mapped[bool] = mapped_column(Boolean, default=False)
    trading_halted: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
    )


class RiskAuditLog(Base):
    """Immutable append-only audit ledger for risk guardrails and Kill Switch actions."""

    __tablename__ = "risk_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(48), index=True)
    actor: Mapped[str] = mapped_column(String(48), default="operator")
    broker_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    details: Mapped[str] = mapped_column(Text)
    cancelled_orders: Mapped[int] = mapped_column(Integer, default=0)
    flattened_positions: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class AuthRevokedToken(Base):
    """Persisted revocation blocklist for short-lived signed JWT session identifiers."""

    __tablename__ = "auth_revoked_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class OrderIntent(Base):
    """Write-ahead durable order intent preventing duplicate dispatch on retries/timeouts."""

    __tablename__ = "order_intents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_order_id: Mapped[str] = mapped_column(String(36), unique=True, index=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True, default="manual")
    broker_id: Mapped[str] = mapped_column(String(32), index=True)
    symbol: Mapped[str] = mapped_column(String(48), index=True)
    side: Mapped[str] = mapped_column(String(8))
    order_type: Mapped[str] = mapped_column(String(16))
    qty_str: Mapped[str] = mapped_column(String(32))
    price_str: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), index=True, default="PENDING_DISPATCH")
    broker_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    filled_qty_str: Mapped[str] = mapped_column(String(32), default="0")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    before_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
    )


class BrokerSessionState(Base):
    """Persisted daily session lifecycle state (IST trading day) for brokers like Kotak Neo."""

    __tablename__ = "broker_session_states"

    broker_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    session_state: Mapped[str] = mapped_column(String(32), default="UNAUTHENTICATED")
    trading_day_ist: Mapped[str | None] = mapped_column(String(16), nullable=True)
    algo_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verified_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    session_base_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    encrypted_session_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    daily_orders_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    daily_orders_count: Mapped[int] = mapped_column(Integer, default=0)
    last_auth_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    message: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
    )


class NotificationConfig(Base):
    """Persisted encrypted outbound alert channels (Telegram Bot, Webhook)."""

    __tablename__ = "notification_configs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default="default")
    telegram_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    webhook_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    encrypted_secrets: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
    )


class DevNotificationInbox(Base):
    """Local dev mock inbox recording Telegram and email notifications when creds are unset."""

    __tablename__ = "dev_notification_inbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    channel: Mapped[str] = mapped_column(String(24), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="INFO")
    recipient: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    subject: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    delivered_live: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

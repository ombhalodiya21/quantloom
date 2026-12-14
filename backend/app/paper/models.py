from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    inspect,
    text,
)
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from ..config import normalize_async_database_url


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for QuantLoom paper trading persistence tables."""


class PublicContactMessage(Base):
    """Sanitized public contact submissions, persisted without network identifiers."""

    __tablename__ = "public_contact_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), index=True)
    subject: Mapped[str] = mapped_column(String(160))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class PaperPortfolio(Base):
    __tablename__ = "paper_portfolios"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), default="QuantLoom Paper Ledger")
    broker_mode: Mapped[str] = mapped_column(String(32), default="quantloom_local")
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    initial_cash: Mapped[Decimal] = mapped_column(
        Numeric(24, 10, asdecimal=True), default=Decimal("100000.0")
    )
    cash_balance: Mapped[Decimal] = mapped_column(
        Numeric(24, 10, asdecimal=True), default=Decimal("100000.0")
    )
    realized_pnl: Mapped[Decimal] = mapped_column(
        Numeric(24, 10, asdecimal=True), default=Decimal("0.0")
    )
    slippage_bps: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), default=Decimal("5.0")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
    )


class PaperOrder(Base):
    __tablename__ = "paper_orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    portfolio_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("paper_portfolios.id", ondelete="CASCADE"), index=True
    )
    broker_mode: Mapped[str] = mapped_column(String(32), default="quantloom_local")
    external_order_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str] = mapped_column(String(8))
    order_type: Mapped[str] = mapped_column(String(16))
    qty: Mapped[Decimal] = mapped_column(Numeric(24, 10, asdecimal=True))
    filled_qty: Mapped[Decimal] = mapped_column(
        Numeric(24, 10, asdecimal=True), default=Decimal("0.0")
    )
    limit_price: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 10, asdecimal=True), nullable=True
    )
    stop_price: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 10, asdecimal=True), nullable=True
    )
    take_profit_price: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 10, asdecimal=True), nullable=True
    )
    stop_loss_price: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 10, asdecimal=True), nullable=True
    )
    bracket_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    parent_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="OPEN", index=True)
    avg_fill_price: Mapped[Decimal | None] = mapped_column(
        Numeric(24, 10, asdecimal=True), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(String(240), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
    )


class PaperPosition(Base):
    __tablename__ = "paper_positions"
    __table_args__ = (UniqueConstraint("portfolio_id", "symbol", name="uq_paper_pos_port_sym"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    portfolio_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("paper_portfolios.id", ondelete="CASCADE"), index=True
    )
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str] = mapped_column(String(8), default="LONG")
    qty: Mapped[Decimal] = mapped_column(
        Numeric(24, 10, asdecimal=True), default=Decimal("0.0")
    )
    avg_entry_price: Mapped[Decimal] = mapped_column(
        Numeric(24, 10, asdecimal=True), default=Decimal("0.0")
    )
    realized_pnl: Mapped[Decimal] = mapped_column(
        Numeric(24, 10, asdecimal=True), default=Decimal("0.0")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
    )


class PaperFill(Base):
    __tablename__ = "paper_fills"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    portfolio_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("paper_portfolios.id", ondelete="CASCADE"), index=True
    )
    order_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("paper_orders.id", ondelete="CASCADE"), index=True
    )
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str] = mapped_column(String(8))
    order_type: Mapped[str] = mapped_column(String(16))
    qty: Mapped[Decimal] = mapped_column(Numeric(24, 10, asdecimal=True))
    fill_price: Mapped[Decimal] = mapped_column(Numeric(24, 10, asdecimal=True))
    commission: Mapped[Decimal] = mapped_column(
        Numeric(24, 10, asdecimal=True), default=Decimal("0.0")
    )
    slippage_cost: Mapped[Decimal] = mapped_column(
        Numeric(24, 10, asdecimal=True), default=Decimal("0.0")
    )
    realized_pnl: Mapped[Decimal] = mapped_column(
        Numeric(24, 10, asdecimal=True), default=Decimal("0.0")
    )
    broker_mode: Mapped[str] = mapped_column(String(32), default="quantloom_local")
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class PaperStrategyRun(Base):
    __tablename__ = "paper_strategy_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    portfolio_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("paper_portfolios.id", ondelete="CASCADE"), index=True
    )
    symbol: Mapped[str] = mapped_column(String(32))
    timeframe: Mapped[str] = mapped_column(String(8), default="1m")
    broker_mode: Mapped[str] = mapped_column(String(32), default="quantloom_local")
    code: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
    )


def create_paper_engine(database_url: str) -> AsyncEngine:
    """Build an async SQLAlchemy engine supporting SQLite (aiosqlite) and PostgreSQL (asyncpg)."""
    normalized = normalize_async_database_url(database_url)
    is_sqlite = normalized.startswith("sqlite")
    connect_args: dict[str, object] = (
        {"check_same_thread": False, "timeout": 30.0} if is_sqlite else {}
    )
    return create_async_engine(
        normalized,
        echo=False,
        future=True,
        connect_args=connect_args,
        pool_pre_ping=not is_sqlite,
    )


def create_paper_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create a typed async session maker bound to the provided SQLAlchemy engine."""
    return async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


async def init_paper_db(engine: AsyncEngine) -> None:
    """Create paper trading database tables idempotently and migrate v1.1.0 columns."""
    async with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            await conn.execute(text("PRAGMA journal_mode=WAL"))
            await conn.execute(text("PRAGMA busy_timeout=15000"))
        await conn.run_sync(Base.metadata.create_all)

        def _migrate_columns(sync_conn: object) -> None:
            inspector = inspect(sync_conn)
            if inspector.has_table("risk_configs"):
                cols = {c["name"] for c in inspector.get_columns("risk_configs")}
                if "trading_halted" not in cols:
                    sync_conn.execute(  # type: ignore[attr-defined]
                        text(
                            "ALTER TABLE risk_configs "
                            "ADD COLUMN trading_halted BOOLEAN DEFAULT FALSE"
                        )
                    )
            if inspector.has_table("backtest_runs"):
                run_cols = {c["name"] for c in inspector.get_columns("backtest_runs")}
                additions = [
                    ("symbol", "VARCHAR(32)"),
                    ("timeframe", "VARCHAR(8)"),
                    ("commission_model", "VARCHAR(32)"),
                    ("india_segment", "VARCHAR(24)"),
                    ("params_json", "JSON"),
                    ("metrics_json", "JSON"),
                    ("equity_curve_json", "JSON"),
                    ("drawdown_series_json", "JSON"),
                    ("trades_json", "JSON"),
                    ("tax_breakdown_json", "JSON"),
                    ("logs_json", "JSON"),
                    ("currency", "VARCHAR(12) DEFAULT 'USD'"),
                    ("margin_mode", "VARCHAR(24) DEFAULT 'CASH'"),
                ]
                for col_name, col_type in additions:
                    if col_name not in run_cols:
                        sync_conn.execute(  # type: ignore[attr-defined]
                            text(f"ALTER TABLE backtest_runs ADD COLUMN {col_name} {col_type}")
                        )
            if inspector.has_table("optimization_jobs"):
                opt_cols = {c["name"] for c in inspector.get_columns("optimization_jobs")}
                for col_name, col_type in [
                    ("walk_forward_matrix_json", "JSON"),
                    ("spp_summary_json", "JSON"),
                ]:
                    if col_name not in opt_cols:
                        sync_conn.execute(  # type: ignore[attr-defined]
                            text(f"ALTER TABLE optimization_jobs ADD COLUMN {col_name} {col_type}")
                        )
            if inspector.has_table("users"):
                u_cols = {c["name"] for c in inspector.get_columns("users")}
                for col_name, col_def in [
                    ("totp_enabled", "BOOLEAN DEFAULT FALSE"),
                    ("totp_secret_encrypted", "TEXT"),
                ]:
                    if col_name not in u_cols:
                        sync_conn.execute(  # type: ignore[attr-defined]
                            text(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")
                        )
            if inspector.has_table("security_audit_logs"):
                s_cols = {c["name"] for c in inspector.get_columns("security_audit_logs")}
                for col_name, col_def in [
                    ("chain_seq", "INTEGER DEFAULT 0"),
                    ("prev_hash", f"VARCHAR(64) DEFAULT '{'0' * 64}'"),
                    ("entry_hash", "VARCHAR(64) DEFAULT ''"),
                ]:
                    if col_name not in s_cols:
                        sync_conn.execute(  # type: ignore[attr-defined]
                            text(f"ALTER TABLE security_audit_logs ADD COLUMN {col_name} {col_def}")
                        )
            if inspector.has_table("risk_audit_logs"):
                r_cols = {c["name"] for c in inspector.get_columns("risk_audit_logs")}
                for col_name, col_def in [
                    ("prev_hash", f"VARCHAR(64) DEFAULT '{'0' * 64}'"),
                    ("entry_hash", "VARCHAR(64) DEFAULT ''"),
                ]:
                    if col_name not in r_cols:
                        sync_conn.execute(  # type: ignore[attr-defined]
                            text(f"ALTER TABLE risk_audit_logs ADD COLUMN {col_name} {col_def}")
                        )

        await conn.run_sync(_migrate_columns)

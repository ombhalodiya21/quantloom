"""Phase 1 migration: 2FA, WebAuthn, hash-chained audit, API usage, Numeric paper ledger."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0017_security_auth_gdpr"
down_revision = "0016_sprint1_community_public"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "users" in tables:
        user_cols = {col["name"] for col in inspector.get_columns("users")}
        if "totp_enabled" not in user_cols:
            op.add_column(
                "users",
                sa.Column(
                    "totp_enabled",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.text("false"),
                ),
            )
        if "totp_secret_encrypted" not in user_cols:
            op.add_column(
                "users",
                sa.Column("totp_secret_encrypted", sa.Text(), nullable=True),
            )

    if "security_audit_logs" in tables:
        sec_cols = {col["name"] for col in inspector.get_columns("security_audit_logs")}
        if "chain_seq" not in sec_cols:
            op.add_column(
                "security_audit_logs",
                sa.Column(
                    "chain_seq",
                    sa.Integer(),
                    nullable=False,
                    server_default=sa.text("0"),
                ),
            )
        if "prev_hash" not in sec_cols:
            op.add_column(
                "security_audit_logs",
                sa.Column(
                    "prev_hash",
                    sa.String(64),
                    nullable=False,
                    server_default="0" * 64,
                ),
            )
        if "entry_hash" not in sec_cols:
            op.add_column(
                "security_audit_logs",
                sa.Column(
                    "entry_hash",
                    sa.String(64),
                    nullable=False,
                    server_default="",
                ),
            )

    if "risk_audit_logs" in tables:
        risk_cols = {col["name"] for col in inspector.get_columns("risk_audit_logs")}
        if "prev_hash" not in risk_cols:
            op.add_column(
                "risk_audit_logs",
                sa.Column(
                    "prev_hash",
                    sa.String(64),
                    nullable=False,
                    server_default="0" * 64,
                ),
            )
        if "entry_hash" not in risk_cols:
            op.add_column(
                "risk_audit_logs",
                sa.Column(
                    "entry_hash",
                    sa.String(64),
                    nullable=False,
                    server_default="",
                ),
            )

    if "user_passkeys" not in tables:
        op.create_table(
            "user_passkeys",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("credential_id", sa.String(512), nullable=False, unique=True),
            sa.Column("public_key_b64", sa.Text(), nullable=False),
            sa.Column("sign_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("label", sa.String(80), nullable=False, server_default="Passkey"),
            sa.Column("transports", sa.JSON(), nullable=False),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_user_passkeys_user_id", "user_passkeys", ["user_id"])
        op.create_index("ix_user_passkeys_credential_id", "user_passkeys", ["credential_id"])

    if "user_api_usage" not in tables:
        op.create_table(
            "user_api_usage",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("usage_date", sa.String(10), nullable=False),
            sa.Column(
                "request_count", sa.Integer(), nullable=False, server_default=sa.text("0")
            ),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "usage_date", name="uq_user_api_usage_day"),
        )
        op.create_index("ix_user_api_usage_user_id", "user_api_usage", ["user_id"])
        op.create_index("ix_user_api_usage_usage_date", "user_api_usage", ["usage_date"])

    numeric_cols_by_table: dict[str, list[tuple[str, sa.Numeric, bool]]] = {
        "paper_portfolios": [
            ("initial_cash", sa.Numeric(24, 10), False),
            ("cash_balance", sa.Numeric(24, 10), False),
            ("realized_pnl", sa.Numeric(24, 10), False),
            ("slippage_bps", sa.Numeric(12, 4), False),
        ],
        "paper_orders": [
            ("qty", sa.Numeric(24, 10), False),
            ("filled_qty", sa.Numeric(24, 10), False),
            ("limit_price", sa.Numeric(24, 10), True),
            ("stop_price", sa.Numeric(24, 10), True),
            ("take_profit_price", sa.Numeric(24, 10), True),
            ("stop_loss_price", sa.Numeric(24, 10), True),
            ("avg_fill_price", sa.Numeric(24, 10), True),
        ],
        "paper_positions": [
            ("qty", sa.Numeric(24, 10), False),
            ("avg_entry_price", sa.Numeric(24, 10), False),
            ("realized_pnl", sa.Numeric(24, 10), False),
        ],
        "paper_fills": [
            ("qty", sa.Numeric(24, 10), False),
            ("fill_price", sa.Numeric(24, 10), False),
            ("commission", sa.Numeric(24, 10), False),
            ("slippage_cost", sa.Numeric(24, 10), False),
            ("realized_pnl", sa.Numeric(24, 10), False),
        ],
    }
    for table_name, cols in numeric_cols_by_table.items():
        if table_name not in tables:
            continue
        existing = {c["name"] for c in inspector.get_columns(table_name)}
        with op.batch_alter_table(table_name) as batch_op:
            for col_name, col_type, is_nullable in cols:
                if col_name in existing:
                    batch_op.alter_column(
                        col_name,
                        existing_type=sa.Float(),
                        type_=col_type,
                        existing_nullable=is_nullable,
                    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "user_api_usage" in tables:
        op.drop_index("ix_user_api_usage_usage_date", table_name="user_api_usage")
        op.drop_index("ix_user_api_usage_user_id", table_name="user_api_usage")
        op.drop_table("user_api_usage")

    if "user_passkeys" in tables:
        op.drop_index("ix_user_passkeys_credential_id", table_name="user_passkeys")
        op.drop_index("ix_user_passkeys_user_id", table_name="user_passkeys")
        op.drop_table("user_passkeys")

    if "risk_audit_logs" in tables:
        with op.batch_alter_table("risk_audit_logs") as batch_op:
            batch_op.drop_column("entry_hash")
            batch_op.drop_column("prev_hash")

    if "security_audit_logs" in tables:
        with op.batch_alter_table("security_audit_logs") as batch_op:
            batch_op.drop_column("entry_hash")
            batch_op.drop_column("prev_hash")
            batch_op.drop_column("chain_seq")

    if "users" in tables:
        with op.batch_alter_table("users") as batch_op:
            batch_op.drop_column("totp_secret_encrypted")
            batch_op.drop_column("totp_enabled")

"""Add global account roles, verification state, and immutable security audit events."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision = "0010_global_admin_email"
down_revision = "0009_data_community"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column("users", sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "users",
        sa.Column("role", sa.String(16), nullable=False, server_default="USER"),
    )
    op.add_column(
        "users",
        sa.Column("is_global_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_users_is_global_admin", "users", ["is_global_admin"])
    op.execute(
        "UPDATE users SET email_verified_at = created_at "
        "WHERE email_verified = TRUE AND email_verified_at IS NULL"
    )

    op.create_table(
        "email_verification_tokens_new",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_email_verification_tokens_token_hash"),
    )
    bind = op.get_bind()
    old_rows = bind.execute(
        sa.text(
            "SELECT token_hash, user_id, expires_at, used_at, created_at "
            "FROM email_verification_tokens"
        )
    ).mappings()
    for row in old_rows:
        used_at = row["used_at"] or datetime.now(UTC)
        bind.execute(
            sa.text(
                "INSERT INTO email_verification_tokens_new "
                "(id, token_hash, user_id, expires_at, used_at, created_at) "
                "VALUES (:id, :token_hash, :user_id, :expires_at, :used_at, :created_at)"
            ),
            {**row, "id": str(uuid.uuid4()), "used_at": used_at},
        )
    op.drop_table("email_verification_tokens")
    op.rename_table("email_verification_tokens_new", "email_verification_tokens")
    op.create_index(
        "ix_email_verification_tokens_user_id", "email_verification_tokens", ["user_id"]
    )
    op.create_index(
        "ix_email_verification_tokens_expires_at", "email_verification_tokens", ["expires_at"]
    )
    op.create_index(
        "ix_email_verification_tokens_token_hash", "email_verification_tokens", ["token_hash"]
    )

    op.create_table(
        "security_audit_logs",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("actor_user_id", sa.String(36), nullable=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("target_type", sa.String(64), nullable=True),
        sa.Column("target_id", sa.String(128), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_security_audit_logs_actor_user_id",
        "security_audit_logs",
        ["actor_user_id"],
    )
    op.create_index("ix_security_audit_logs_event_type", "security_audit_logs", ["event_type"])
    op.create_index("ix_security_audit_logs_created_at", "security_audit_logs", ["created_at"])

    dialect = bind.dialect.name
    if dialect == "sqlite":
        op.execute(
            "CREATE TRIGGER security_audit_logs_no_update BEFORE UPDATE ON security_audit_logs "
            "BEGIN SELECT RAISE(ABORT, 'security audit records are immutable'); END"
        )
        op.execute(
            "CREATE TRIGGER security_audit_logs_no_delete BEFORE DELETE ON security_audit_logs "
            "BEGIN SELECT RAISE(ABORT, 'security audit records are immutable'); END"
        )
    elif dialect == "postgresql":
        op.execute(
            "CREATE FUNCTION quantloom_reject_audit_mutation() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN RAISE EXCEPTION 'security audit records are immutable'; END; $$"
        )
        op.execute(
            "CREATE TRIGGER security_audit_logs_immutable BEFORE UPDATE OR DELETE "
            "ON security_audit_logs FOR EACH ROW EXECUTE FUNCTION quantloom_reject_audit_mutation()"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS security_audit_logs_no_update")
        op.execute("DROP TRIGGER IF EXISTS security_audit_logs_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS security_audit_logs_immutable ON security_audit_logs")
        op.execute("DROP FUNCTION IF EXISTS quantloom_reject_audit_mutation()")
    op.drop_index("ix_security_audit_logs_created_at", table_name="security_audit_logs")
    op.drop_index("ix_security_audit_logs_event_type", table_name="security_audit_logs")
    op.drop_index("ix_security_audit_logs_actor_user_id", table_name="security_audit_logs")
    op.drop_table("security_audit_logs")
    op.drop_index("ix_email_verification_tokens_token_hash", table_name="email_verification_tokens")
    op.drop_index("ix_email_verification_tokens_expires_at", table_name="email_verification_tokens")
    op.drop_index("ix_email_verification_tokens_user_id", table_name="email_verification_tokens")
    op.create_table(
        "email_verification_tokens_old",
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("token_hash"),
    )
    op.execute(
        "INSERT INTO email_verification_tokens_old "
        "(token_hash, user_id, expires_at, used_at, created_at) "
        "SELECT token_hash, user_id, expires_at, used_at, created_at FROM email_verification_tokens"
    )
    op.drop_table("email_verification_tokens")
    op.rename_table("email_verification_tokens_old", "email_verification_tokens")
    op.create_index(
        "ix_email_verification_tokens_user_id", "email_verification_tokens", ["user_id"]
    )
    op.create_index(
        "ix_email_verification_tokens_expires_at", "email_verification_tokens", ["expires_at"]
    )
    op.drop_index("ix_users_is_global_admin", table_name="users")
    op.drop_column("users", "is_global_admin")
    op.drop_column("users", "role")
    op.drop_column("users", "disabled_at")
    op.drop_column("users", "is_active")
    op.drop_column("users", "email_verified_at")

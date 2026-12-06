"""Add broker_session_states and notification_configs tables."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0003_v110_kotak_notifications"
down_revision = "0002_v110_resilience"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "broker_session_states",
        sa.Column("broker_id", sa.String(length=32), nullable=False),
        sa.Column("session_state", sa.String(length=32), nullable=False),
        sa.Column("trading_day_ist", sa.String(length=16), nullable=True),
        sa.Column("algo_id", sa.String(length=64), nullable=True),
        sa.Column("verified_ip", sa.String(length=64), nullable=True),
        sa.Column("last_auth_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("broker_id"),
    )

    op.create_table(
        "notification_configs",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("telegram_enabled", sa.Boolean(), nullable=False),
        sa.Column("webhook_enabled", sa.Boolean(), nullable=False),
        sa.Column("encrypted_secrets", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("notification_configs")
    op.drop_table("broker_session_states")

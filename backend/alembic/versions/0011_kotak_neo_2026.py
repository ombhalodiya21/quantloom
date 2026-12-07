"""Add Kotak Neo 2026 secondary IP, dynamic baseUrl/session payload, and daily order count."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0011_kotak_neo_2026"
down_revision = "0010_global_admin_email"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "encrypted_broker_credentials",
        sa.Column("secondary_static_ip", sa.String(64), nullable=True),
    )
    op.add_column(
        "broker_session_states",
        sa.Column("session_base_url", sa.String(255), nullable=True),
    )
    op.add_column(
        "broker_session_states",
        sa.Column("encrypted_session_payload", sa.Text(), nullable=True),
    )
    op.add_column(
        "broker_session_states",
        sa.Column("daily_orders_date", sa.String(16), nullable=True),
    )
    op.add_column(
        "broker_session_states",
        sa.Column("daily_orders_count", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("broker_session_states", "daily_orders_count")
    op.drop_column("broker_session_states", "daily_orders_date")
    op.drop_column("broker_session_states", "encrypted_session_payload")
    op.drop_column("broker_session_states", "session_base_url")
    op.drop_column("encrypted_broker_credentials", "secondary_static_ip")

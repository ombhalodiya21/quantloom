"""Add User OAuth2 fields and DevNotificationInbox persistence."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0012_oauth_notifications"
down_revision = "0011_kotak_neo_2026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    user_cols = {col["name"] for col in inspector.get_columns("users")}
    if "oauth_provider" not in user_cols:
        op.add_column("users", sa.Column("oauth_provider", sa.String(24), nullable=True))
    if "oauth_subject" not in user_cols:
        op.add_column("users", sa.Column("oauth_subject", sa.String(128), nullable=True))
    if "avatar_url" not in user_cols:
        op.add_column("users", sa.Column("avatar_url", sa.String(512), nullable=True))

    existing_tables = set(inspector.get_table_names())
    if "dev_notification_inbox" not in existing_tables:
        op.create_table(
            "dev_notification_inbox",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("channel", sa.String(24), nullable=False),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("severity", sa.String(16), nullable=False, server_default="INFO"),
            sa.Column("recipient", sa.String(255), nullable=False, server_default=""),
            sa.Column("subject", sa.String(255), nullable=False, server_default=""),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("delivered_live", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("dev_notification_inbox")
    op.drop_column("users", "avatar_url")
    op.drop_column("users", "oauth_subject")
    op.drop_column("users", "oauth_provider")

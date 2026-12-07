"""Combined Pack A migration: M4 multi-deployments/notifications + M5 data quality."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0015_pack_a_live_data"
down_revision = "0014_phase3_backtests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "notification_configs" in tables:
        nc_cols = {col["name"] for col in inspector.get_columns("notification_configs")}
        add_nc = [
            (
                "email_enabled",
                sa.Column(
                    "email_enabled", sa.Boolean(), nullable=False, server_default=sa.text("0")
                ),
            ),
            (
                "sms_enabled",
                sa.Column("sms_enabled", sa.Boolean(), nullable=False, server_default=sa.text("0")),
            ),
            (
                "email_to",
                sa.Column("email_to", sa.String(254), nullable=False, server_default=""),
            ),
            ("sms_to", sa.Column("sms_to", sa.String(32), nullable=False, server_default="")),
            (
                "webhook_kind",
                sa.Column("webhook_kind", sa.String(24), nullable=False, server_default="generic"),
            ),
        ]
        for col_name, col in add_nc:
            if col_name not in nc_cols:
                op.add_column("notification_configs", col)

    if "notifications" not in tables:
        op.create_table(
            "notifications",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column("category", sa.String(24), nullable=False, server_default="SYSTEM"),
            sa.Column("severity", sa.String(16), nullable=False, server_default="INFO"),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("body", sa.Text(), nullable=False, server_default=""),
            sa.Column("action_url", sa.String(255), nullable=True),
            sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
        op.create_index("ix_notifications_category", "notifications", ["category"])
        op.create_index("ix_notifications_read_at", "notifications", ["read_at"])
        op.create_index("ix_notifications_created_at", "notifications", ["created_at"])

    if "notification_preferences" not in tables:
        op.create_table(
            "notification_preferences",
            sa.Column("user_id", sa.String(36), primary_key=True),
            sa.Column("channels_json", sa.JSON(), nullable=False),
            sa.Column("quiet_hours_start", sa.String(8), nullable=True),
            sa.Column("quiet_hours_end", sa.String(8), nullable=True),
            sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )

    if "deployment_runs" not in tables:
        op.create_table(
            "deployment_runs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column("project_id", sa.String(36), nullable=True),
            sa.Column("broker", sa.String(32), nullable=False, server_default="quantloom_local"),
            sa.Column("mode", sa.String(16), nullable=False, server_default="PAPER"),
            sa.Column("symbol", sa.String(32), nullable=False, server_default="BTCUSDT"),
            sa.Column("timeframe", sa.String(8), nullable=False, server_default="1h"),
            sa.Column("status", sa.String(24), nullable=False, server_default="RUNNING"),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("uptime_seconds", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("restart_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_error", sa.Text(), nullable=False, server_default=""),
            sa.Column("baseline_backtest_id", sa.String(36), nullable=True),
            sa.Column("unrealized_pnl", sa.String(40), nullable=False, server_default="0.00"),
            sa.Column("realized_pnl", sa.String(40), nullable=False, server_default="0.00"),
            sa.Column("equity_curve_json", sa.JSON(), nullable=False),
            sa.Column("code", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_deployment_runs_user_id", "deployment_runs", ["user_id"])
        op.create_index("ix_deployment_runs_project_id", "deployment_runs", ["project_id"])
        op.create_index("ix_deployment_runs_mode", "deployment_runs", ["mode"])
        op.create_index("ix_deployment_runs_status", "deployment_runs", ["status"])
        op.create_index("ix_deployment_runs_created_at", "deployment_runs", ["created_at"])

    if "deployment_logs" not in tables:
        op.create_table(
            "deployment_logs",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("deployment_id", sa.String(36), nullable=False),
            sa.Column("level", sa.String(16), nullable=False, server_default="INFO"),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_deployment_logs_deployment_id", "deployment_logs", ["deployment_id"])
        op.create_index("ix_deployment_logs_level", "deployment_logs", ["level"])
        op.create_index("ix_deployment_logs_created_at", "deployment_logs", ["created_at"])

    if "dataset_quality_snapshots" not in tables:
        op.create_table(
            "dataset_quality_snapshots",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("dataset_id", sa.String(64), nullable=False),
            sa.Column("symbol", sa.String(32), nullable=False),
            sa.Column("timeframe", sa.String(8), nullable=False, server_default="1h"),
            sa.Column("coverage_pct", sa.Float(), nullable=False, server_default="100"),
            sa.Column("quality_badge", sa.String(32), nullable=False, server_default="VERIFIED"),
            sa.Column("report_json", sa.JSON(), nullable=False),
            sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_dataset_quality_snapshots_dataset_id",
            "dataset_quality_snapshots",
            ["dataset_id"],
        )
        op.create_index(
            "ix_dataset_quality_snapshots_symbol",
            "dataset_quality_snapshots",
            ["symbol"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    for tbl in (
        "dataset_quality_snapshots",
        "deployment_logs",
        "deployment_runs",
        "notification_preferences",
        "notifications",
    ):
        if tbl in tables:
            op.drop_table(tbl)

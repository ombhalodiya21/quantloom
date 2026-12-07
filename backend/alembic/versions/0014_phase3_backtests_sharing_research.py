"""Add Phase 3 persistent backtest metadata, analytics arrays, and sharing columns."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0014_phase3_backtests"
down_revision = "0013_phase2_projects_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {col["name"] for col in inspector.get_columns("backtest_runs")}
    indexes = {idx["name"] for idx in inspector.get_indexes("backtest_runs")}

    add_specs = [
        ("name", sa.Column("name", sa.String(160), nullable=False, server_default="Backtest Run")),
        ("notes", sa.Column("notes", sa.Text(), nullable=False, server_default="")),
        (
            "benchmark_symbol",
            sa.Column("benchmark_symbol", sa.String(32), nullable=True, server_default="BTCUSDT"),
        ),
        ("dsr_score", sa.Column("dsr_score", sa.Float(), nullable=True)),
        ("pbo_score", sa.Column("pbo_score", sa.Float(), nullable=True)),
        ("drawdown_json", sa.Column("drawdown_json", sa.JSON(), nullable=True)),
        ("rolling_sharpe_json", sa.Column("rolling_sharpe_json", sa.JSON(), nullable=True)),
        ("monthly_returns_json", sa.Column("monthly_returns_json", sa.JSON(), nullable=True)),
        ("orders_json", sa.Column("orders_json", sa.JSON(), nullable=True)),
        ("logs_text", sa.Column("logs_text", sa.Text(), nullable=False, server_default="")),
        ("share_token", sa.Column("share_token", sa.String(64), nullable=True)),
        (
            "is_shared",
            sa.Column("is_shared", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        ),
    ]
    for col_name, column in add_specs:
        if col_name not in cols:
            op.add_column("backtest_runs", column)

    if "ix_backtest_runs_share_token" not in indexes:
        op.create_index(
            "ix_backtest_runs_share_token",
            "backtest_runs",
            ["share_token"],
            unique=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {col["name"] for col in inspector.get_columns("backtest_runs")}
    indexes = {idx["name"] for idx in inspector.get_indexes("backtest_runs")}
    if "ix_backtest_runs_share_token" in indexes:
        op.drop_index("ix_backtest_runs_share_token", table_name="backtest_runs")
    for col_name in (
        "is_shared",
        "share_token",
        "logs_text",
        "orders_json",
        "monthly_returns_json",
        "rolling_sharpe_json",
        "drawdown_json",
        "pbo_score",
        "dsr_score",
        "benchmark_symbol",
        "notes",
        "name",
    ):
        if col_name in cols:
            op.drop_column("backtest_runs", col_name)

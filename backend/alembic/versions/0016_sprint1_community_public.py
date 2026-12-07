"""Sprint 1 migration: public strategy DSR/rating/clone fields, StrategyRating, ServiceHeartbeat."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0016_sprint1_community_public"
down_revision = "0015_pack_a_live_data"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "public_strategies" in tables:
        ps_cols = {col["name"] for col in inspector.get_columns("public_strategies")}
        add_cols = [
            ("project_id", sa.Column("project_id", sa.String(36), nullable=True)),
            ("backtest_id", sa.Column("backtest_id", sa.String(36), nullable=True)),
            (
                "sharpe",
                sa.Column("sharpe", sa.Float(), nullable=False, server_default=sa.text("0")),
            ),
            (
                "dsr_score",
                sa.Column("dsr_score", sa.Float(), nullable=False, server_default=sa.text("0")),
            ),
            ("cagr", sa.Column("cagr", sa.Float(), nullable=False, server_default=sa.text("0"))),
            (
                "max_drawdown",
                sa.Column("max_drawdown", sa.Float(), nullable=False, server_default=sa.text("0")),
            ),
            (
                "trade_count",
                sa.Column("trade_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
            ),
            (
                "four_gate_verdict",
                sa.Column(
                    "four_gate_verdict",
                    sa.String(32),
                    nullable=False,
                    server_default="PAPER-READY",
                ),
            ),
            (
                "avg_rating",
                sa.Column("avg_rating", sa.Float(), nullable=False, server_default=sa.text("0")),
            ),
            (
                "rating_count",
                sa.Column(
                    "rating_count", sa.Integer(), nullable=False, server_default=sa.text("0")
                ),
            ),
            (
                "clone_count",
                sa.Column(
                    "clone_count", sa.Integer(), nullable=False, server_default=sa.text("0")
                ),
            ),
        ]
        for col_name, col in add_cols:
            if col_name not in ps_cols:
                op.add_column("public_strategies", col)

    if "strategy_ratings" not in tables:
        op.create_table(
            "strategy_ratings",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "strategy_id",
                sa.String(36),
                sa.ForeignKey("public_strategies.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("stars", sa.Integer(), nullable=False),
            sa.Column("review", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "strategy_id", name="uq_strategy_rating_user_strategy"),
        )
        op.create_index("ix_strategy_ratings_user_id", "strategy_ratings", ["user_id"])
        op.create_index("ix_strategy_ratings_strategy_id", "strategy_ratings", ["strategy_id"])

    if "service_heartbeats" not in tables:
        op.create_table(
            "service_heartbeats",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("service_name", sa.String(48), nullable=False),
            sa.Column("status", sa.String(24), nullable=False),
            sa.Column("latency_ms", sa.Float(), nullable=False, server_default=sa.text("0")),
            sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_service_heartbeats_service_name", "service_heartbeats", ["service_name"]
        )
        op.create_index("ix_service_heartbeats_checked_at", "service_heartbeats", ["checked_at"])


def downgrade() -> None:
    op.drop_table("service_heartbeats")
    op.drop_table("strategy_ratings")

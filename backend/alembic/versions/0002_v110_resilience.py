"""Add trading_halted to risk_configs and write-ahead order_intents table."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0002_v110_resilience"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("risk_configs") as batch_op:
        batch_op.add_column(
            sa.Column(
                "trading_halted",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )

    op.create_table(
        "order_intents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("client_order_id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("broker_id", sa.String(length=32), nullable=False),
        sa.Column("symbol", sa.String(length=48), nullable=False),
        sa.Column("side", sa.String(length=8), nullable=False),
        sa.Column("order_type", sa.String(length=16), nullable=False),
        sa.Column("qty_str", sa.String(length=32), nullable=False),
        sa.Column("price_str", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("broker_order_id", sa.String(length=64), nullable=True),
        sa.Column("filled_qty_str", sa.String(length=32), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("before_snapshot", sa.Text(), nullable=True),
        sa.Column("after_snapshot", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_order_id"),
    )
    op.create_index("ix_order_intents_client_order_id", "order_intents", ["client_order_id"])
    op.create_index("ix_order_intents_run_id", "order_intents", ["run_id"])
    op.create_index("ix_order_intents_broker_id", "order_intents", ["broker_id"])
    op.create_index("ix_order_intents_symbol", "order_intents", ["symbol"])
    op.create_index("ix_order_intents_status", "order_intents", ["status"])
    op.create_index("ix_order_intents_broker_order_id", "order_intents", ["broker_order_id"])


def downgrade() -> None:
    op.drop_index("ix_order_intents_broker_order_id", table_name="order_intents")
    op.drop_index("ix_order_intents_status", table_name="order_intents")
    op.drop_index("ix_order_intents_symbol", table_name="order_intents")
    op.drop_index("ix_order_intents_broker_id", table_name="order_intents")
    op.drop_index("ix_order_intents_run_id", table_name="order_intents")
    op.drop_index("ix_order_intents_client_order_id", table_name="order_intents")
    op.drop_table("order_intents")

    with op.batch_alter_table("risk_configs") as batch_op:
        batch_op.drop_column("trading_halted")

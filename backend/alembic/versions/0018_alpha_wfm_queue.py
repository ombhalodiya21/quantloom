"""Add WFM/SPP optimization columns and backtest currency/margin mode.

Revision ID: 0018_alpha_wfm_queue
Revises: 0017_security_auth_gdpr
Create Date: 2026-12-14 06:30:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0018_alpha_wfm_queue"
down_revision = "0017_security_auth_gdpr"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("backtest_runs") as batch:
        batch.add_column(
            sa.Column("currency", sa.String(length=12), nullable=False, server_default="USD")
        )
        batch.add_column(
            sa.Column("margin_mode", sa.String(length=24), nullable=False, server_default="CASH")
        )

    with op.batch_alter_table("optimization_jobs") as batch:
        batch.add_column(sa.Column("walk_forward_matrix_json", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("spp_summary_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("optimization_jobs") as batch:
        batch.drop_column("spp_summary_json")
        batch.drop_column("walk_forward_matrix_json")

    with op.batch_alter_table("backtest_runs") as batch:
        batch.drop_column("margin_mode")
        batch.drop_column("currency")

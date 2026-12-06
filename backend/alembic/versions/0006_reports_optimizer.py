"""Extend backtest_runs for persistent reports/comparison and add optimizer tables."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0006_reports_optimizer"
down_revision = "0005_projects_orgs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("backtest_runs") as batch_op:
        batch_op.add_column(sa.Column("symbol", sa.String(32), nullable=True))
        batch_op.add_column(sa.Column("timeframe", sa.String(8), nullable=True))
        batch_op.add_column(sa.Column("commission_model", sa.String(32), nullable=True))
        batch_op.add_column(sa.Column("india_segment", sa.String(24), nullable=True))
        batch_op.add_column(sa.Column("params_json", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("metrics_json", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("equity_curve_json", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("drawdown_series_json", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("trades_json", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("tax_breakdown_json", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("logs_json", sa.JSON(), nullable=True))
    op.create_index("ix_backtest_runs_symbol", "backtest_runs", ["symbol"])

    op.create_table(
        "optimization_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=True),
        sa.Column("user_id", sa.String(36), nullable=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("timeframe", sa.String(8), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("objective", sa.String(24), nullable=False),
        sa.Column("param_space_json", sa.JSON(), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("total_runs", sa.Integer(), nullable=False),
        sa.Column("completed_runs", sa.Integer(), nullable=False),
        sa.Column("failed_runs", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("best_run_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_optimization_jobs_project_id", "optimization_jobs", ["project_id"])
    op.create_index("ix_optimization_jobs_user_id", "optimization_jobs", ["user_id"])
    op.create_index("ix_optimization_jobs_status", "optimization_jobs", ["status"])
    op.create_index("ix_optimization_jobs_created_at", "optimization_jobs", ["created_at"])

    op.create_table(
        "optimization_trials",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("job_id", sa.String(36), nullable=False),
        sa.Column("trial_idx", sa.Integer(), nullable=False),
        sa.Column("params_json", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=True),
        sa.Column("objective_score", sa.Float(), nullable=True),
        sa.Column("logs_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["optimization_jobs.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_optimization_trials_job_id", "optimization_trials", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_optimization_trials_job_id", table_name="optimization_trials")
    op.drop_table("optimization_trials")
    op.drop_index("ix_optimization_jobs_created_at", table_name="optimization_jobs")
    op.drop_index("ix_optimization_jobs_status", table_name="optimization_jobs")
    op.drop_index("ix_optimization_jobs_user_id", table_name="optimization_jobs")
    op.drop_index("ix_optimization_jobs_project_id", table_name="optimization_jobs")
    op.drop_table("optimization_jobs")
    op.drop_index("ix_backtest_runs_symbol", table_name="backtest_runs")
    with op.batch_alter_table("backtest_runs") as batch_op:
        for col in (
            "logs_json",
            "tax_breakdown_json",
            "trades_json",
            "drawdown_series_json",
            "equity_curve_json",
            "metrics_json",
            "params_json",
            "india_segment",
            "commission_model",
            "timeframe",
            "symbol",
        ):
            batch_op.drop_column(col)

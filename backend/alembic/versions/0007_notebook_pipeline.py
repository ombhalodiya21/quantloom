"""Add research_notebooks and research_ideas tables."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0007_notebook_pipeline"
down_revision = "0006_reports_optimizer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_notebooks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("cells_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_research_notebooks_project_id", "research_notebooks", ["project_id"]
    )
    op.create_index(
        "ix_research_notebooks_updated_at", "research_notebooks", ["updated_at"]
    )

    op.create_table(
        "research_ideas",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("org_id", sa.String(36), nullable=True),
        sa.Column("owner_id", sa.String(36), nullable=True),
        sa.Column("project_id", sa.String(36), nullable=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("asset_class", sa.String(32), nullable=False),
        sa.Column("stage", sa.String(24), nullable=False),
        sa.Column("priority", sa.String(16), nullable=False),
        sa.Column("linked_notebook_id", sa.String(36), nullable=True),
        sa.Column("latest_backtest_id", sa.String(36), nullable=True),
        sa.Column("scorecard_verdict", sa.String(24), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["linked_notebook_id"], ["research_notebooks.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["latest_backtest_id"], ["backtest_runs.id"], ondelete="SET NULL"
        ),
    )
    op.create_index("ix_research_ideas_org_id", "research_ideas", ["org_id"])
    op.create_index("ix_research_ideas_owner_id", "research_ideas", ["owner_id"])
    op.create_index("ix_research_ideas_project_id", "research_ideas", ["project_id"])
    op.create_index("ix_research_ideas_stage", "research_ideas", ["stage"])
    op.create_index("ix_research_ideas_updated_at", "research_ideas", ["updated_at"])


def downgrade() -> None:
    op.drop_table("research_ideas")
    op.drop_table("research_notebooks")

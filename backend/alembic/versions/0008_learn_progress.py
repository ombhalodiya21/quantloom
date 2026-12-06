"""Add learn_progress table for course lesson completion tracking."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0008_learn_progress"
down_revision = "0007_notebook_pipeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "learn_progress",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("course_slug", sa.String(80), nullable=False),
        sa.Column("lesson_slug", sa.String(80), nullable=False),
        sa.Column("completed", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "user_id",
            "course_slug",
            "lesson_slug",
            name="uq_learn_progress_user_lesson",
        ),
    )
    op.create_index("ix_learn_progress_user_id", "learn_progress", ["user_id"])
    op.create_index("ix_learn_progress_course_slug", "learn_progress", ["course_slug"])


def downgrade() -> None:
    op.drop_table("learn_progress")

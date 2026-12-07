"""Add Phase 2 project folders/tags/sharing, file versions, and activity events."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0013_phase2_projects_versions"
down_revision = "0012_oauth_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    proj_cols = {col["name"] for col in inspector.get_columns("projects")}

    if "folder" not in proj_cols:
        op.add_column(
            "projects",
            sa.Column("folder", sa.String(120), nullable=False, server_default=""),
        )
    if "tags_json" not in proj_cols:
        op.add_column(
            "projects",
            sa.Column("tags_json", sa.JSON(), nullable=False, server_default="[]"),
        )
    if "visibility" not in proj_cols:
        op.add_column(
            "projects",
            sa.Column("visibility", sa.String(24), nullable=False, server_default="PRIVATE"),
        )
    if "share_token" not in proj_cols:
        op.add_column(
            "projects",
            sa.Column("share_token", sa.String(64), nullable=True),
        )
        op.create_index("ix_projects_share_token", "projects", ["share_token"], unique=True)

    existing_tables = set(inspector.get_table_names())
    if "project_file_versions" not in existing_tables:
        op.create_table(
            "project_file_versions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "file_id",
                sa.String(36),
                sa.ForeignKey("project_files.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "project_id",
                sa.String(36),
                sa.ForeignKey("projects.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("version_num", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("content", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "commit_note",
                sa.String(255),
                nullable=False,
                server_default="Saved snapshot",
            ),
            sa.Column("author_id", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_project_file_versions_file_id", "project_file_versions", ["file_id"])
        op.create_index(
            "ix_project_file_versions_project_id", "project_file_versions", ["project_id"]
        )

    if "activity_events" not in existing_tables:
        op.create_table(
            "activity_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column("org_id", sa.String(36), nullable=True),
            sa.Column("action", sa.String(64), nullable=False),
            sa.Column("target_type", sa.String(32), nullable=False),
            sa.Column("target_id", sa.String(64), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_activity_events_user_id", "activity_events", ["user_id"])
        op.create_index("ix_activity_events_org_id", "activity_events", ["org_id"])
        op.create_index("ix_activity_events_created_at", "activity_events", ["created_at"])


def downgrade() -> None:
    op.drop_table("activity_events")
    op.drop_table("project_file_versions")
    op.drop_index("ix_projects_share_token", table_name="projects")
    op.drop_column("projects", "share_token")
    op.drop_column("projects", "visibility")
    op.drop_column("projects", "tags_json")
    op.drop_column("projects", "folder")

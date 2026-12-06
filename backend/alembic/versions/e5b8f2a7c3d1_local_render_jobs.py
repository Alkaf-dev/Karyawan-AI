"""local render jobs: pictures and clips drawn by the owner's own computer

Revision ID: e5b8f2a7c3d1
Revises: d7a3c9e1f4b2
Create Date: 2026-12-07 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5b8f2a7c3d1"
down_revision: Union[str, Sequence[str], None] = "d7a3c9e1f4b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "local_render_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("scene_key", sa.String(length=160), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("seconds", sa.Float(), nullable=False),
        sa.Column("aspect_ratio", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("error", sa.String(length=1000), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["content_projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_local_render_jobs_batch_id", "local_render_jobs", ["batch_id"])
    op.create_index("ix_local_render_jobs_business_id", "local_render_jobs", ["business_id"])
    op.create_index("ix_local_render_jobs_project_id", "local_render_jobs", ["project_id"])
    op.create_index("ix_local_render_jobs_status", "local_render_jobs", ["status"])
    op.create_table(
        "render_agents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )


def downgrade() -> None:
    op.drop_table("render_agents")
    op.drop_index("ix_local_render_jobs_status", table_name="local_render_jobs")
    op.drop_index("ix_local_render_jobs_project_id", table_name="local_render_jobs")
    op.drop_index("ix_local_render_jobs_business_id", table_name="local_render_jobs")
    op.drop_index("ix_local_render_jobs_batch_id", table_name="local_render_jobs")
    op.drop_table("local_render_jobs")

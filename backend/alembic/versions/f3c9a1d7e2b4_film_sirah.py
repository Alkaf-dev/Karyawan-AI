"""film sirah: series, plan, characters, episodes, shots, quota, telegram

Revision ID: f3c9a1d7e2b4
Revises: e5b8f2a7c3d1
Create Date: 2026-12-12 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f3c9a1d7e2b4"
down_revision: Union[str, Sequence[str], None] = "e5b8f2a7c3d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), nullable=False)


def _created() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.add_column(
        "local_render_jobs",
        sa.Column("style", sa.String(length=20), nullable=False, server_default="anime"),
    )

    op.create_table(
        "film_series",
        _id(),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("style", sa.String(length=400), nullable=False),
        sa.Column("rules_note", sa.Text(), nullable=False),
        sa.Column("extra_forbidden", sa.JSON(), nullable=False),
        sa.Column("plan_status", sa.String(length=20), nullable=False),
        sa.Column("plan_error", sa.String(length=1000), nullable=False),
        sa.Column("draft_started_at", sa.DateTime(timezone=True), nullable=True),
        _created(),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_film_series_business_id", "film_series", ["business_id"])

    op.create_table(
        "film_plan_items",
        _id(),
        sa.Column("series_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("era", sa.String(length=120), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("key_events", sa.JSON(), nullable=False),
        sa.Column("source_book", sa.String(length=300), nullable=False),
        sa.Column("episode_id", sa.Uuid(), nullable=True),
        _created(),
        sa.ForeignKeyConstraint(["series_id"], ["film_series.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("series_id", "position", name="uq_film_plan_series_position"),
    )
    op.create_index("ix_film_plan_items_series_id", "film_plan_items", ["series_id"])

    op.create_table(
        "film_characters",
        _id(),
        sa.Column("series_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("sheet_asset_id", sa.Uuid(), nullable=True),
        _created(),
        sa.ForeignKeyConstraint(["series_id"], ["film_series.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("series_id", "key", name="uq_film_character_series_key"),
    )
    op.create_index("ix_film_characters_series_id", "film_characters", ["series_id"])

    op.create_table(
        "film_episodes",
        _id(),
        sa.Column("series_id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("plan_item_id", sa.Uuid(), nullable=True),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("lesson", sa.String(length=500), nullable=False),
        sa.Column("target_seconds", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("error", sa.String(length=1000), nullable=False),
        sa.Column("draft_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        _created(),
        sa.ForeignKeyConstraint(["series_id"], ["film_series.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["content_projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_item_id"], ["film_plan_items.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plan_item_id", name="uq_film_episode_plan_item"),
    )
    op.create_index("ix_film_episodes_series_id", "film_episodes", ["series_id"])
    op.create_index("ix_film_episodes_business_id", "film_episodes", ["business_id"])
    op.create_index("ix_film_episodes_project_id", "film_episodes", ["project_id"])

    op.create_table(
        "film_shots",
        _id(),
        sa.Column("episode_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("start_seconds", sa.Integer(), nullable=False),
        sa.Column("part_title", sa.String(length=200), nullable=False),
        sa.Column("location", sa.String(length=500), nullable=False),
        sa.Column("characters", sa.JSON(), nullable=False),
        sa.Column("start_frame", sa.Text(), nullable=False),
        sa.Column("camera", sa.String(length=500), nullable=False),
        sa.Column("actions", sa.JSON(), nullable=False),
        sa.Column("dialogue", sa.JSON(), nullable=True),
        sa.Column("narration", sa.Text(), nullable=False),
        sa.Column("ambience", sa.String(length=500), nullable=False),
        sa.Column("source_ref", sa.String(length=300), nullable=False),
        sa.Column("approval", sa.String(length=20), nullable=False),
        sa.Column("owner_note", sa.String(length=1000), nullable=False),
        sa.Column("frame_asset_id", sa.Uuid(), nullable=True),
        sa.Column("clip_asset_id", sa.Uuid(), nullable=True),
        _created(),
        sa.ForeignKeyConstraint(["episode_id"], ["film_episodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("episode_id", "number", name="uq_film_shot_episode_number"),
    )
    op.create_index("ix_film_shots_episode_id", "film_shots", ["episode_id"])

    op.create_table(
        "film_quotas",
        _id(),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("shot_ids", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("business_id", "day", name="uq_film_quota_business_day"),
    )
    op.create_index("ix_film_quotas_business_id", "film_quotas", ["business_id"])

    op.create_table(
        "telegram_links",
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("chat_id", sa.String(length=40), nullable=True),
        sa.Column("link_code", sa.String(length=16), nullable=True),
        sa.Column("code_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )

    op.create_table(
        "telegram_state",
        _id(),
        sa.Column("update_offset", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("telegram_state")
    op.drop_table("telegram_links")
    op.drop_index("ix_film_quotas_business_id", table_name="film_quotas")
    op.drop_table("film_quotas")
    op.drop_index("ix_film_shots_episode_id", table_name="film_shots")
    op.drop_table("film_shots")
    op.drop_index("ix_film_episodes_project_id", table_name="film_episodes")
    op.drop_index("ix_film_episodes_business_id", table_name="film_episodes")
    op.drop_index("ix_film_episodes_series_id", table_name="film_episodes")
    op.drop_table("film_episodes")
    op.drop_index("ix_film_characters_series_id", table_name="film_characters")
    op.drop_table("film_characters")
    op.drop_index("ix_film_plan_items_series_id", table_name="film_plan_items")
    op.drop_table("film_plan_items")
    op.drop_index("ix_film_series_business_id", table_name="film_series")
    op.drop_table("film_series")
    op.drop_column("local_render_jobs", "style")

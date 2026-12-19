"""film episode video and youtube upload

Revision ID: b8e3f0a5c2d7
Revises: a7d2e9c4b1f6
Create Date: 2026-12-19 14:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b8e3f0a5c2d7"
down_revision: Union[str, Sequence[str], None] = "a7d2e9c4b1f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = (
    ("video_status", sa.String(length=20), "none"),
    ("video_error", sa.String(length=1000), ""),
    ("video_url", sa.String(length=500), ""),
    ("youtube_video_id", sa.String(length=40), ""),
    ("youtube_privacy", sa.String(length=20), ""),
)


def upgrade() -> None:
    for name, kind, default in COLUMNS:
        op.add_column("film_episodes", sa.Column(name, kind, nullable=False, server_default=default))
    op.add_column("film_episodes", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("film_episodes", "published_at")
    for name, _kind, _default in reversed(COLUMNS):
        op.drop_column("film_episodes", name)

"""hadith library and film episode references

Revision ID: a7d2e9c4b1f6
Revises: f3c9a1d7e2b4
Create Date: 2026-12-19 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a7d2e9c4b1f6"
down_revision: Union[str, Sequence[str], None] = "f3c9a1d7e2b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("film_episodes", sa.Column("refs", sa.JSON(), nullable=True))
    op.create_table(
        "hadith_texts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("collection", sa.String(length=20), nullable=False),
        sa.Column("number", sa.String(length=20), nullable=False),
        sa.Column("book", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("arabic", sa.Text(), nullable=False, server_default=""),
        sa.Column("arabic_plain", sa.Text(), nullable=False, server_default=""),
        sa.Column("indonesian", sa.Text(), nullable=False, server_default=""),
        sa.Column("grade", sa.String(length=100), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("collection", "number", name="uq_hadith_collection_number"),
    )
    op.create_index("ix_hadith_texts_collection", "hadith_texts", ["collection"])


def downgrade() -> None:
    op.drop_index("ix_hadith_texts_collection", table_name="hadith_texts")
    op.drop_table("hadith_texts")
    op.drop_column("film_episodes", "refs")

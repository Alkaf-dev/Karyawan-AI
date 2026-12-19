"""film series automatic script approval

Revision ID: c4f1a8d6e3b9
Revises: b8e3f0a5c2d7
Create Date: 2026-12-19 15:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4f1a8d6e3b9"
down_revision: Union[str, Sequence[str], None] = "b8e3f0a5c2d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("film_series", sa.Column("auto_approve", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    op.drop_column("film_series", "auto_approve")

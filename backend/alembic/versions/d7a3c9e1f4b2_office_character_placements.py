"""office character placements: library characters placed in rooms by the owner

Revision ID: d7a3c9e1f4b2
Revises: c4d1e7a9b2f0
Create Date: 2026-12-07 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d7a3c9e1f4b2"
down_revision: Union[str, Sequence[str], None] = "c4d1e7a9b2f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "office_character_placements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=True),
        sa.Column("character_id", sa.String(length=8), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("role", sa.String(length=30), nullable=True),
        sa.Column("x", sa.Numeric(8, 3), nullable=False),
        sa.Column("y", sa.Numeric(8, 3), nullable=False),
        sa.Column("posture", sa.String(length=12), nullable=False),
        sa.Column("activity", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["room_id"], ["office_rooms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["office_employees.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("employee_id", name="uq_office_placement_employee"),
    )
    op.create_index(
        op.f("ix_office_character_placements_business_id"), "office_character_placements", ["business_id"]
    )
    op.create_index(
        "ix_office_placements_business_room", "office_character_placements", ["business_id", "room_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_office_placements_business_room", table_name="office_character_placements")
    op.drop_index(op.f("ix_office_character_placements_business_id"), table_name="office_character_placements")
    op.drop_table("office_character_placements")

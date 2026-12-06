"""budget spend precision: store fractions of a cent

Revision ID: c4d1e7a9b2f0
Revises: bc856e8ea46e
Create Date: 2026-12-06 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4d1e7a9b2f0"
down_revision: Union[str, Sequence[str], None] = "bc856e8ea46e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = ("spent_amount", "ai_spent")


def upgrade() -> None:
    with op.batch_alter_table("business_budgets") as batch:
        for column in COLUMNS:
            batch.alter_column(
                column,
                existing_type=sa.Numeric(14, 2),
                type_=sa.Numeric(14, 6),
                existing_nullable=False,
            )
    # Rebuild AI spend from the per-call cost log, which always had 6-decimal precision.
    op.execute(
        """
        UPDATE business_budgets SET ai_spent = COALESCE((
            SELECT SUM(l.cost_usd) FROM ai_usage_logs l
            WHERE l.business_id = business_budgets.business_id
              AND substr(CAST(l.created_at AS TEXT), 1, 7) = business_budgets.month
        ), 0)
        """
    )
    op.execute("UPDATE business_budgets SET spent_amount = ai_spent WHERE spent_amount < ai_spent")


def downgrade() -> None:
    with op.batch_alter_table("business_budgets") as batch:
        for column in COLUMNS:
            batch.alter_column(
                column,
                existing_type=sa.Numeric(14, 6),
                type_=sa.Numeric(14, 2),
                existing_nullable=False,
            )

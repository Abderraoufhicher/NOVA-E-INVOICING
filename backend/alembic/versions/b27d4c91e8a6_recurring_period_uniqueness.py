"""Prevent duplicate documents for a recurring schedule period.

Revision ID: b27d4c91e8a6
Revises: a12f9c7e4b31
"""
from alembic import op
import sqlalchemy as sa

revision = "b27d4c91e8a6"
down_revision = "a12f9c7e4b31"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("recurring_period", sa.Date(), nullable=True))
    op.create_unique_constraint(
        "uq_document_recurring_period",
        "documents",
        ["recurring_id", "recurring_period"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_document_recurring_period", "documents", type_="unique")
    op.drop_column("documents", "recurring_period")

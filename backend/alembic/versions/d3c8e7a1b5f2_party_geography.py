"""Add geographic fields to customer and supplier profiles.

Revision ID: d3c8e7a1b5f2
Revises: c3a9f4b8d1e2
"""
from alembic import op
import sqlalchemy as sa

revision = "d3c8e7a1b5f2"
down_revision = "c3a9f4b8d1e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("customers", "suppliers"):
        op.add_column(table, sa.Column("city", sa.String(length=120), server_default="", nullable=True))
        op.add_column(table, sa.Column("country", sa.String(length=100), server_default="", nullable=True))


def downgrade() -> None:
    for table in ("suppliers", "customers"):
        op.drop_column(table, "country")
        op.drop_column(table, "city")

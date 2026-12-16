"""Add auditable supplier payment history.

Revision ID: c31e6a9b2d44
Revises: b27d4c91e8a6
"""
from alembic import op
import sqlalchemy as sa

revision = "c31e6a9b2d44"
down_revision = "b27d4c91e8a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "purchase_payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("purchase_id", sa.Integer(), sa.ForeignKey("purchases.id"), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("method", sa.String(50), nullable=True),
        sa.Column("date", sa.Date(), nullable=True),
        sa.Column("reference", sa.String(255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(30), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_purchase_payments_company_id", "purchase_payments", ["company_id"])
    op.create_index("ix_purchase_payments_purchase_id", "purchase_payments", ["purchase_id"])


def downgrade() -> None:
    op.drop_index("ix_purchase_payments_purchase_id", table_name="purchase_payments")
    op.drop_index("ix_purchase_payments_company_id", table_name="purchase_payments")
    op.drop_table("purchase_payments")

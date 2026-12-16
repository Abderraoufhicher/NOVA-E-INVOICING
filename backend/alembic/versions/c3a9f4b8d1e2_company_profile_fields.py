"""Add legal and invoice profile fields to company settings.

Revision ID: c3a9f4b8d1e2
Revises: f6c2d8a1e947
"""
from alembic import op
import sqlalchemy as sa

revision = "c3a9f4b8d1e2"
down_revision = "f6c2d8a1e947"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("legal_name", sa.String(length=255), server_default="", nullable=True))
    op.add_column("companies", sa.Column("website", sa.String(length=500), server_default="", nullable=True))
    op.add_column("companies", sa.Column("city", sa.String(length=120), server_default="", nullable=True))
    op.add_column("companies", sa.Column("registration_number", sa.String(length=100), server_default="", nullable=True))
    op.add_column("companies", sa.Column("bank_details", sa.Text(), server_default="", nullable=True))
    op.add_column("companies", sa.Column("footer_text", sa.Text(), server_default="", nullable=True))


def downgrade() -> None:
    op.drop_column("companies", "footer_text")
    op.drop_column("companies", "bank_details")
    op.drop_column("companies", "registration_number")
    op.drop_column("companies", "city")
    op.drop_column("companies", "website")
    op.drop_column("companies", "legal_name")

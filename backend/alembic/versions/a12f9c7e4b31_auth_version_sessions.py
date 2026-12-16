"""Add per-user authentication version for session revocation.

Revision ID: a12f9c7e4b31
Revises: 7ffcfbd62eb6
"""
from alembic import op
import sqlalchemy as sa

revision = "a12f9c7e4b31"
down_revision = "7ffcfbd62eb6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("auth_version", sa.Integer(), server_default="0", nullable=False),
    )
    op.alter_column("users", "auth_version", server_default=None)


def downgrade() -> None:
    op.drop_column("users", "auth_version")

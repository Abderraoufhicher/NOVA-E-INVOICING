"""Add maximum reminders per invoice setting.

Revision ID: d42a6e1c9f73
Revises: c31e6a9b2d44
"""
from alembic import op
import sqlalchemy as sa

revision = "d42a6e1c9f73"
down_revision = "c31e6a9b2d44"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "reminder_settings",
        sa.Column("max_reminders", sa.Integer(), server_default="3", nullable=False),
    )
    op.alter_column("reminder_settings", "max_reminders", server_default=None)


def downgrade() -> None:
    op.drop_column("reminder_settings", "max_reminders")

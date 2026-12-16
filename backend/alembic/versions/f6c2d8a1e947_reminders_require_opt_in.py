"""Require explicit opt-in for existing automated reminder settings.

Revision ID: f6c2d8a1e947
Revises: e53a1b7c9d24
"""
from alembic import op

revision = "f6c2d8a1e947"
down_revision = "e53a1b7c9d24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Previous defaults enabled reminders for every new tenant. Require an
    # administrator to opt in explicitly after this safety change.
    op.execute("UPDATE reminder_settings SET enabled = false")


def downgrade() -> None:
    # Deliberately do not re-enable customer emails during a rollback.
    pass

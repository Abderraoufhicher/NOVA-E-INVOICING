"""Preserve original day and month-end for recurring invoice schedules.

Revision ID: e53a1b7c9d24
Revises: d42a6e1c9f73
"""
from alembic import op
import sqlalchemy as sa
import calendar

revision = "e53a1b7c9d24"
down_revision = "d42a6e1c9f73"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "recurring_invoices",
        sa.Column("anchor_day", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "recurring_invoices",
        sa.Column("anchor_is_month_end", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, next_date FROM recurring_invoices")
    ).fetchall()
    for row in rows:
        scheduled = row.next_date
        if scheduled:
            is_month_end = scheduled.day == calendar.monthrange(scheduled.year, scheduled.month)[1]
            connection.execute(
                sa.text(
                    "UPDATE recurring_invoices SET anchor_day = :day, "
                    "anchor_is_month_end = :month_end WHERE id = :id"
                ),
                {"day": scheduled.day, "month_end": is_month_end, "id": row.id},
            )
    op.alter_column("recurring_invoices", "anchor_day", server_default=None)
    op.alter_column("recurring_invoices", "anchor_is_month_end", server_default=None)


def downgrade() -> None:
    op.drop_column("recurring_invoices", "anchor_is_month_end")
    op.drop_column("recurring_invoices", "anchor_day")

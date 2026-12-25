"""Дата и версия единственной ручной отметки оплаты занятия."""

import sqlalchemy as sa
from alembic import op


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lesson_payments",
        sa.Column("lesson_id", sa.Uuid(), primary_key=True),
        sa.Column("tutor_id", sa.Uuid(), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("version", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["tutor_id", "lesson_id"], ["lessons.tutor_id", "lessons.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_payments_tutor_day", "lesson_payments", ["tutor_id", "paid_on"])


def downgrade() -> None:
    op.drop_table("lesson_payments")

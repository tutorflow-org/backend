"""Тема занятия и закрытые контакты представителя ученика."""

import sqlalchemy as sa
from alembic import op


revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("lessons", sa.Column("topic", sa.String(150)))
    op.add_column("lesson_series", sa.Column("topic", sa.String(150)))
    op.add_column("students", sa.Column("guardian", sa.LargeBinary()))


def downgrade() -> None:
    op.drop_column("students", "guardian")
    op.drop_column("lesson_series", "topic")
    op.drop_column("lessons", "topic")

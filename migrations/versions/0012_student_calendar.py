"""Граница доступной ученику истории при подключении к карточке."""

import sqlalchemy as sa
from alembic import op


revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("lessons", sa.Column("student_excluded_at", sa.DateTime(timezone=True)))
    op.execute("""
        UPDATE lessons AS l
        SET student_excluded_at = c.connected_at
        FROM student_connections AS c
        WHERE l.tutor_id = c.tutor_id AND l.student_id = c.student_id
          AND c.connected_at IS NOT NULL AND c.revoked_at IS NULL
          AND (l.ends_at <= c.connected_at OR l.hidden_at IS NOT NULL OR l.status <> 'planned'
               OR (l.created_at <= c.connected_at AND l.updated_at > c.connected_at))
    """)


def downgrade() -> None:
    op.drop_column("lessons", "student_excluded_at")

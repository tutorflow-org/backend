"Сохранять факт прежних подключений на карточке после удаления аккаунта"

import sqlalchemy as sa
from alembic import op


revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "students",
        sa.Column("connection_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.execute(
        """
        UPDATE students AS s
           SET connection_count = (
               SELECT count(*) FROM student_connections AS c
                WHERE c.student_id = s.id AND c.tutor_id = s.tutor_id
                  AND c.connected_at IS NOT NULL
           )
        """
    )


def downgrade() -> None:
    op.drop_column("students", "connection_count")

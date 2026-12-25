"""Постоянные позиции занятий в еженедельной серии."""

import sqlalchemy as sa
from alembic import op


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("lessons", sa.Column("series_id", sa.Uuid()))
    op.add_column("lessons", sa.Column("series_index", sa.Integer()))
    op.add_column("lessons", sa.Column("series_timezone", sa.String(128)))
    op.create_unique_constraint(
        "uq_lessons_occurrence", "lessons", ["tutor_id", "series_id", "series_index"]
    )
    op.create_check_constraint(
        "ck_lessons_occurrence",
        "lessons",
        "(series_id IS NULL AND series_index IS NULL AND series_timezone IS NULL) OR "
        "(series_id IS NOT NULL AND series_index IS NOT NULL AND series_index >= 0 "
        "AND series_timezone IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_lessons_occurrence", "lessons", type_="check")
    op.drop_constraint("uq_lessons_occurrence", "lessons", type_="unique")
    op.drop_column("lessons", "series_timezone")
    op.drop_column("lessons", "series_index")
    op.drop_column("lessons", "series_id")

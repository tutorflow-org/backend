"""Расписание индивидуальных занятий с привязкой к владельцу карточки."""

import sqlalchemy as sa
from alembic import op


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lessons",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tutor_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["tutor_id", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("tutor_id", "id", name="uq_lessons_tutor_id"),
        sa.CheckConstraint("starts_at < ends_at", name="ck_lessons_interval"),
        sa.CheckConstraint("price BETWEEN 0 AND 999999", name="ck_lessons_price"),
        sa.CheckConstraint(
            "status IN ('planned','completed','cancelled')", name="ck_lessons_status"
        ),
    )
    op.create_index("ix_lessons_calendar", "lessons", ["tutor_id", "starts_at", "id"])
    op.create_index("ix_lessons_student", "lessons", ["tutor_id", "student_id", "starts_at"])


def downgrade() -> None:
    op.drop_table("lessons")

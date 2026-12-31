"Домашние задания, черновики, вложения и история оценивания"

import sqlalchemy as sa
from alembic import op


revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "homework",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("tutor_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=True),
        sa.Column("pending", sa.Boolean(), nullable=False),
        sa.Column("lesson_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("instruction", sa.String(), nullable=False),
        sa.Column("files", sa.JSON(), nullable=False),
        sa.Column("completion", sa.String(length=16), nullable=False),
        sa.Column("grading", sa.String(length=16), nullable=False),
        sa.Column("maximum", sa.Numeric(precision=10, scale=1), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Uuid(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("graded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("grade", sa.Numeric(precision=10, scale=1), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('assigned','submitted','revision','graded','cancelled')",
            name="ck_homework_status",
        ),
        sa.CheckConstraint("(grade IS NULL) = (graded_at IS NULL)", name="ck_homework_graded"),
        sa.ForeignKeyConstraint(["connection_id"], ["student_connections.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["lesson_id"], ["lessons.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["tutor_id", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("batch_id", "student_id", name="uq_homework_batch_student"),
    )
    op.create_index(
        "ix_homework_connection", "homework", ["connection_id", "assigned_at"], unique=False
    )
    op.create_index("ix_homework_due", "homework", ["due_at"], unique=False)
    op.create_index("ix_homework_lesson", "homework", ["lesson_id"], unique=False)
    op.create_index(
        "ix_homework_tutor_student",
        "homework",
        ["tutor_id", "student_id", "assigned_at"],
        unique=False,
    )
    op.create_table(
        "homework_drafts",
        sa.Column("homework_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("files", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["homework_id"], ["homework.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("homework_id"),
    )
    op.create_table(
        "homework_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("homework_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(), nullable=True),
        sa.Column("instruction", sa.String(), nullable=True),
        sa.Column("answer", sa.String(), nullable=True),
        sa.Column("files", sa.JSON(), nullable=False),
        sa.Column("grade", sa.Numeric(precision=10, scale=1), nullable=True),
        sa.Column("comment", sa.String(), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["actor_id"], ["accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["homework_id"], ["homework.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_homework_event", "homework_events", ["homework_id", "occurred_at"], unique=False
    )
    op.create_table(
        "homework_files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("issue_id", sa.Uuid(), nullable=False),
        sa.Column("material_id", sa.Uuid(), nullable=False),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["issue_id"], ["homework.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["material_id"], ["materials.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("issue_id", "material_id", name="uq_homework_material"),
    )
    op.create_index("ix_homework_file_material", "homework_files", ["material_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_homework_file_material", table_name="homework_files")
    op.drop_table("homework_files")
    op.drop_index("ix_homework_event", table_name="homework_events")
    op.drop_table("homework_events")
    op.drop_table("homework_drafts")
    op.drop_index("ix_homework_tutor_student", table_name="homework")
    op.drop_index("ix_homework_lesson", table_name="homework")
    op.drop_index("ix_homework_due", table_name="homework")
    op.drop_index("ix_homework_connection", table_name="homework")
    op.drop_table("homework")

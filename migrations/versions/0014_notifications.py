"Уведомления и настройки напоминаний"

import sqlalchemy as sa
from alembic import op


revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_lessons_reminders", "lessons", ["starts_at"], unique=False)
    op.create_table(
        "notification_reads",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id", "event_id"),
    )
    op.create_table(
        "reminder_preferences",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("day_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hour_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("assignment_day", sa.Boolean(), nullable=False),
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
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_table(
        "lesson_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=True),
        sa.Column("lesson_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("days", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["connection_id"], ["student_connections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["lesson_id"], ["lessons.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_event_account", "lesson_events", ["account_id", "occurred_at"], unique=False
    )
    op.create_index("ix_event_lesson", "lesson_events", ["lesson_id"], unique=False)
    op.add_column(
        "lessons",
        sa.Column(
            "remind_from",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_index("ix_lessons_reminders", table_name="lessons")
    op.drop_column("lessons", "remind_from")
    op.drop_index("ix_event_lesson", table_name="lesson_events")
    op.drop_index("ix_event_account", table_name="lesson_events")
    op.drop_table("lesson_events")
    op.drop_table("reminder_preferences")
    op.drop_table("notification_reads")

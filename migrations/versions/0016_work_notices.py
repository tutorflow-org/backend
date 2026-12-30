"Уведомления о работах и границы напоминаний после возврата ученика"

import sqlalchemy as sa
from alembic import op


revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "work_notices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["connection_id"], ["student_connections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_work_notices_account", "work_notices", ["account_id", "occurred_at"], unique=False
    )
    op.create_index(
        "ix_work_notices_activity", "work_notices", ["work_id", "kind", "occurred_at"], unique=False
    )
    op.add_column(
        "reminder_preferences",
        sa.Column("assignment_since", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("students", sa.Column("restored_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("students", "restored_at")
    op.drop_column("reminder_preferences", "assignment_since")
    op.drop_index("ix_work_notices_activity", table_name="work_notices")
    op.drop_index("ix_work_notices_account", table_name="work_notices")
    op.drop_table("work_notices")

"""Карточки учеников и квитанции действий в пределах кабинета."""

import sqlalchemy as sa
from alembic import op


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def _timestamps():
    return [
        sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_table(
        "students",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tutor_id", sa.Uuid(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("duration", sa.Integer()),
        sa.Column("price", sa.Integer()),
        sa.Column("contacts", sa.LargeBinary()),
        sa.Column("notes", sa.LargeBinary()),
        *_timestamps(),
        sa.UniqueConstraint("tutor_id", "id", name="uq_students_tutor_id"),
        sa.CheckConstraint("duration BETWEEN 1 AND 720", name="ck_students_duration"),
        sa.CheckConstraint("price BETWEEN 0 AND 999999", name="ck_students_price"),
    )
    op.create_table(
        "action_receipts",
        sa.Column(
            "tutor_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("key", sa.Uuid(), primary_key=True),
        sa.Column("action", sa.String(48), nullable=False),
        sa.Column("fingerprint", sa.LargeBinary(), nullable=False),
        sa.Column("result_id", sa.Uuid(), nullable=False),
        *_timestamps(),
    )


def downgrade() -> None:
    op.drop_table("action_receipts")
    op.drop_table("students")

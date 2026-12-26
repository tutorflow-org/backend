"""Приглашения, активные подключения и история исправлений связи."""

import sqlalchemy as sa
from alembic import op


revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "student_connections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tutor_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), unique=True),
        sa.Column("encrypted_token", sa.LargeBinary()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("accounts.id", ondelete="CASCADE")),
        sa.Column("connected_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["tutor_id", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "(connected_at IS NULL) = (account_id IS NULL)", name="ck_connections_account"
        ),
    )

    for name, columns in (
        ("uq_current_student", ["student_id"]),
        ("uq_current_account", ["account_id", "tutor_id"]),
    ):
        op.create_index(
            name,
            "student_connections",
            columns,
            unique=True,
            postgresql_where=sa.text("revoked_at IS NULL"),
            sqlite_where=sa.text("revoked_at IS NULL"),
        )

    op.create_index("ix_student_history", "student_connections", ["student_id", "connected_at"])


def downgrade() -> None:
    op.drop_table("student_connections")

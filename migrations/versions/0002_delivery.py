"""Сроки обработки писем, результаты команд и очистка временных данных."""

import sqlalchemy as sa
from alembic import op


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("registrations", sa.Column("target_id", sa.Uuid()))
    op.add_column("registrations", sa.Column("target_hash", sa.String()))
    op.add_column("registrations", sa.Column("queued_at", sa.DateTime(timezone=True)))
    op.add_column("registrations", sa.Column("retry_at", sa.DateTime(timezone=True)))
    op.add_column(
        "registrations", sa.Column("attempt", sa.Integer(), nullable=False, server_default="0")
    )
    op.execute(
        "UPDATE registrations SET target_id=id, target_hash=password_hash, queued_at=updated_at, retry_at=now() WHERE pending_id IS NOT NULL"
    )
    op.create_index(
        "ix_registrations_due",
        "registrations",
        ["retry_at"],
        postgresql_where=sa.text("pending_id IS NOT NULL"),
    )
    op.create_index("ix_registrations_updated", "registrations", ["updated_at"])
    op.add_column(
        "login_attempts",
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_login_attempts_updated_at", "login_attempts", ["updated_at"])
    op.create_table(
        "registration_commands",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("registration_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("delivery_id", sa.Uuid(), unique=True),
        sa.Column("outcome", sa.String(40), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )


def downgrade() -> None:
    op.drop_table("registration_commands")
    op.drop_column("login_attempts", "updated_at")
    op.drop_index("ix_registrations_due", table_name="registrations")
    op.drop_index("ix_registrations_updated", table_name="registrations")

    for column in ("attempt", "queued_at", "retry_at", "target_hash", "target_id"):
        op.drop_column("registrations", column)

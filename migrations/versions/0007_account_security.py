"""Одноразовые коды и очередь уведомлений об изменении доступа."""

import sqlalchemy as sa
from alembic import op


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "account_security_mail",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("accounts.id", ondelete="CASCADE")),
        sa.Column("session_digest", sa.String(64)),
        sa.Column("code_id", sa.Uuid()),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("pending_id", sa.Uuid()),
        sa.Column("retry_at", sa.DateTime(timezone=True)),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )

    for field in ("account_id", "retry_at", "updated_at"):
        op.create_index(f"ix_account_security_mail_{field}", "account_security_mail", [field])

    op.create_index(
        "uq_account_security_code",
        "account_security_mail",
        ["kind", "email"],
        unique=True,
        postgresql_where=sa.text("kind IN ('reset', 'email')"),
    )


def downgrade() -> None:
    op.drop_table("account_security_mail")

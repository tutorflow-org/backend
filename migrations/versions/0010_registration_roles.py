"""Роли действующей заявки и ожидающего подтверждения доставки."""

import sqlalchemy as sa
from alembic import op


revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "registrations", sa.Column("role", sa.String(24), nullable=False, server_default="tutor")
    )
    op.add_column("registrations", sa.Column("target_role", sa.String(24)))
    op.create_check_constraint(
        "ck_registration_role", "registrations", "role IN ('tutor', 'student')"
    )
    op.create_check_constraint(
        "ck_registration_target_role",
        "registrations",
        "target_role IS NULL OR target_role IN ('tutor', 'student')",
    )


def downgrade() -> None:
    op.execute(
        "UPDATE registration_commands SET outcome='registration_ended' "
        "WHERE outcome IN ('pending', 'sent') AND registration_id IN ("
        "SELECT id FROM registrations WHERE role='student' OR target_role='student' "
        "UNION SELECT target_id FROM registrations WHERE role='student' OR target_role='student')"
    )
    op.execute("DELETE FROM registrations WHERE role='student' OR target_role='student'")
    op.drop_constraint("ck_registration_target_role", "registrations", type_="check")
    op.drop_constraint("ck_registration_role", "registrations", type_="check")
    op.drop_column("registrations", "target_role")
    op.drop_column("registrations", "role")

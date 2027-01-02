"""Разделить проверенные редакции по шаблонам и сохранить их материалы."""

import sqlalchemy as sa
from alembic import op


revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "exam_sources",
        sa.Column("template", sa.String(), server_default="ru-2027", nullable=False),
    )
    op.add_column(
        "exam_sources",
        sa.Column("presentation", sa.JSON(), server_default="{}", nullable=False),
    )
    op.add_column(
        "exam_sources",
        sa.Column("answer_keys", sa.JSON(), server_default="[]", nullable=False),
    )
    op.drop_constraint("uq_exam_code_revision", "exam_sources", type_="unique")
    op.create_unique_constraint(
        "uq_exam_template_code_revision", "exam_sources", ["template", "code", "revision"]
    )
    op.drop_index("ix_exam_position", table_name="exam_sources")
    op.create_index("ix_exam_position", "exam_sources", ["template", "active", "position"])


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM exam_sources
                WHERE template <> 'ru-2027'
                   OR presentation::jsonb <> '{}'::jsonb
                   OR answer_keys::jsonb <> '[]'::jsonb
            ) THEN
                RAISE EXCEPTION 'Cannot downgrade a populated multi-template exam catalog';
            END IF;
        END;
        $$
        """
    )
    op.drop_index("ix_exam_position", table_name="exam_sources")
    op.create_index("ix_exam_position", "exam_sources", ["active", "position"])
    op.drop_constraint("uq_exam_template_code_revision", "exam_sources", type_="unique")
    op.create_unique_constraint("uq_exam_code_revision", "exam_sources", ["code", "revision"])
    op.drop_column("exam_sources", "answer_keys")
    op.drop_column("exam_sources", "presentation")
    op.drop_column("exam_sources", "template")

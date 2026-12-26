"""Шаблоны недель, исключения и граница видимости занятий."""

import sqlalchemy as sa
from alembic import op


revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("lessons", sa.Column("hidden_at", sa.DateTime(timezone=True)))
    op.add_column("lessons", sa.Column("series_date", sa.Date()))
    op.add_column("lessons", sa.Column("revision", sa.Uuid()))
    op.add_column(
        "lessons",
        sa.Column("is_exception", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_table(
        "lesson_series",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tutor_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("timezone", sa.String(128), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("starts_at", sa.Time(), nullable=False),
        sa.Column("days", sa.JSON(), nullable=False),
        sa.Column("until", sa.Date()),
        sa.Column("generated_until", sa.Date(), nullable=False),
        sa.Column("next_index", sa.Integer(), nullable=False),
        sa.Column("excluded", sa.JSON(), nullable=False),
        sa.Column("duration", sa.Integer(), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("hidden_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["tutor_id", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint("duration BETWEEN 1 AND 720", name="ck_series_duration"),
        sa.CheckConstraint("price BETWEEN 0 AND 999999", name="ck_series_price"),
    )
    op.create_index(
        "ix_series_active", "lesson_series", ["tutor_id", "hidden_at", "generated_until"]
    )
    op.create_index("ix_series_student", "lesson_series", ["tutor_id", "student_id"])
    op.execute("""
        WITH source AS (
            SELECT *, (starts_at AT TIME ZONE series_timezone) - series_index * interval '7 days' AS anchor
            FROM lessons WHERE series_id IS NOT NULL
        ), sizes AS (
            SELECT series_id, mode() WITHIN GROUP (ORDER BY anchor) AS anchor,
                   max(series_index) AS last_index
            FROM source GROUP BY series_id
        )
        INSERT INTO lesson_series (
            id, tutor_id, student_id, timezone, starts_on, starts_at, days,
            until, generated_until, next_index, excluded, duration, price
        )
        SELECT l.series_id, l.tutor_id, l.student_id, l.series_timezone,
               s.anchor::date, s.anchor::time, json_build_array(extract(isodow FROM s.anchor)::int),
               s.anchor::date + s.last_index * 7, s.anchor::date + s.last_index * 7,
               s.last_index + 1, '[]'::json, extract(epoch FROM l.ends_at - l.starts_at)::int / 60, l.price
        FROM source l JOIN sizes s USING (series_id) WHERE l.series_index = s.last_index
    """)
    op.execute("""
        UPDATE lessons l SET series_date = s.starts_on + l.series_index * 7,
               is_exception = (l.starts_at AT TIME ZONE s.timezone) <>
                   (s.starts_on + l.series_index * 7) + s.starts_at
        FROM lesson_series s WHERE l.series_id = s.id AND l.tutor_id = s.tutor_id
    """)


def downgrade() -> None:
    op.drop_table("lesson_series")

    for column in ("is_exception", "revision", "series_date", "hidden_at"):
        op.drop_column("lessons", column)

"""Занятия и ограничения принадлежности карточки репетитору."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    select,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


class LessonRow(Timestamps, Base):
    __tablename__ = "lessons"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tutor_id", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        UniqueConstraint("tutor_id", "id", name="uq_lessons_tutor_id"),
        UniqueConstraint("tutor_id", "series_id", "series_index", name="uq_lessons_occurrence"),
        CheckConstraint(
            "(series_id IS NULL AND series_index IS NULL AND series_timezone IS NULL) OR "
            "(series_id IS NOT NULL AND series_index IS NOT NULL AND series_index >= 0 "
            "AND series_timezone IS NOT NULL)",
            name="ck_lessons_occurrence",
        ),
        Index("ix_lessons_calendar", "tutor_id", "starts_at", "id"),
        Index("ix_lessons_student", "tutor_id", "student_id", "starts_at"),
        CheckConstraint("starts_at < ends_at", name="ck_lessons_interval"),
        CheckConstraint("price BETWEEN 0 AND 999999", name="ck_lessons_price"),
        CheckConstraint("status IN ('planned','completed','cancelled')", name="ck_lessons_status"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tutor_id: Mapped[UUID]
    student_id: Mapped[UUID]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    price: Mapped[int]
    series_id: Mapped[UUID | None]
    series_index: Mapped[int | None]
    series_timezone: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16))


lesson_facts = select(
    LessonRow.id,
    LessonRow.tutor_id,
    LessonRow.student_id,
    LessonRow.starts_at,
    LessonRow.price,
    LessonRow.status,
).subquery("lesson_facts")

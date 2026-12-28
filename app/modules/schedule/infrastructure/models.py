"""Занятия и ограничения принадлежности карточки репетитору."""

from datetime import date, datetime, time
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    false,
    func,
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
        Index("ix_lessons_reminders", "starts_at"),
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
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    student_excluded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    series_date: Mapped[date | None]
    is_exception: Mapped[bool] = mapped_column(default=False, server_default=false())
    remind_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    revision: Mapped[UUID | None]


class SeriesRow(Timestamps, Base):
    __tablename__ = "lesson_series"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tutor_id", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        CheckConstraint("duration BETWEEN 1 AND 720", name="ck_series_duration"),
        CheckConstraint("price BETWEEN 0 AND 999999", name="ck_series_price"),
        Index("ix_series_active", "tutor_id", "hidden_at", "generated_until"),
        Index("ix_series_student", "tutor_id", "student_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tutor_id: Mapped[UUID]
    student_id: Mapped[UUID]
    timezone: Mapped[str] = mapped_column(String(128))
    starts_on: Mapped[date]
    starts_at: Mapped[time]
    days: Mapped[list[int]] = mapped_column(JSON)
    until: Mapped[date | None]
    generated_until: Mapped[date]
    next_index: Mapped[int]
    excluded: Mapped[list[str]] = mapped_column(JSON)
    duration: Mapped[int]
    price: Mapped[int]
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


lesson_facts = select(
    LessonRow.id,
    LessonRow.tutor_id,
    LessonRow.student_id,
    LessonRow.starts_at,
    LessonRow.ends_at,
    LessonRow.hidden_at,
    LessonRow.price,
    LessonRow.status,
).subquery("lesson_facts")


lesson_access = select(
    LessonRow.id,
    LessonRow.tutor_id,
    LessonRow.student_id,
    LessonRow.starts_at,
    LessonRow.ends_at,
    LessonRow.hidden_at,
    LessonRow.student_excluded_at,
    LessonRow.remind_from,
    LessonRow.status,
).subquery("lesson_access")

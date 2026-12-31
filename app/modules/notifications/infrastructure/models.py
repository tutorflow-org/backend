"""Журнал изменений расписания, прочтения и настройки пользователя."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


class EventRow(Base):
    __tablename__ = "lesson_events"
    __table_args__ = (
        Index("ix_event_account", "account_id", "occurred_at"),
        Index("ix_event_lesson", "lesson_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    connection_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("student_connections.id", ondelete="CASCADE")
    )
    lesson_id: Mapped[UUID] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(32))
    days: Mapped[list[int] | None] = mapped_column(JSON)


class ReadRow(Base):
    __tablename__ = "notification_reads"
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PreferencesRow(Timestamps, Base):
    __tablename__ = "reminder_preferences"
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    day_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hour_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assignment_day: Mapped[bool]
    assignment_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkNoticeRow(Base):
    __tablename__ = "work_notices"
    __table_args__ = (
        Index("ix_work_notices_account", "account_id", "occurred_at"),
        Index("ix_work_notices_activity", "work_id", "kind", "occurred_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    connection_id: Mapped[UUID] = mapped_column(
        ForeignKey("student_connections.id", ondelete="CASCADE")
    )
    work_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(32))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

"""Закрытые отчёты без исходных ответов и контактов."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, ForeignKeyConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ReportRow(Base):
    __tablename__ = "progress_reports"
    __table_args__ = (
        ForeignKeyConstraint(
            ["owner", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        Index("ix_report_owner_date", "owner", "student_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner: Mapped[UUID]
    student_id: Mapped[UUID]
    audience_id: Mapped[UUID | None]
    name: Mapped[str]
    start: Mapped[date]
    end: Mapped[date]
    lines: Mapped[list[str]] = mapped_column(JSON)
    comment: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    generation: Mapped[UUID | None]


class HistoryRow(Base):
    __tablename__ = "closed_histories"
    __table_args__ = (Index("ix_history_owner", "owner", "closed_at"),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    student_id: Mapped[UUID | None]
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lessons: Mapped[list[str]] = mapped_column(JSON)
    results: Mapped[list[dict[str, str | None]]] = mapped_column(JSON)
    files: Mapped[list[str]] = mapped_column(JSON)

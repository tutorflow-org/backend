"""Назначения, история сдач и оценок, закрытые черновики и привязки материалов."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    select,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


class HomeworkRow(Timestamps, Base):
    __tablename__ = "homework"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tutor_id", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        UniqueConstraint("batch_id", "student_id", name="uq_homework_batch_student"),
        CheckConstraint(
            "status IN ('assigned','submitted','revision','graded','cancelled')",
            name="ck_homework_status",
        ),
        CheckConstraint("(grade IS NULL) = (graded_at IS NULL)", name="ck_homework_graded"),
        Index("ix_homework_tutor_student", "tutor_id", "student_id", "assigned_at"),
        Index("ix_homework_connection", "connection_id", "assigned_at"),
        Index("ix_homework_due", "due_at"),
        Index("ix_homework_lesson", "lesson_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    batch_id: Mapped[UUID]
    tutor_id: Mapped[UUID]
    student_id: Mapped[UUID]
    connection_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("student_connections.id", ondelete="SET NULL")
    )
    pending: Mapped[bool]
    lesson_id: Mapped[UUID | None] = mapped_column(ForeignKey("lessons.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    instruction: Mapped[str]
    files: Mapped[list[str]] = mapped_column(JSON)
    completion: Mapped[str] = mapped_column(String(16))
    grading: Mapped[str] = mapped_column(String(16))
    maximum: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    status: Mapped[str] = mapped_column(String(16))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[UUID]
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    grade: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))


class HomeworkEventRow(Base):
    __tablename__ = "homework_events"
    __table_args__ = (Index("ix_homework_event", "homework_id", "occurred_at"),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    homework_id: Mapped[UUID] = mapped_column(ForeignKey("homework.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    title: Mapped[str | None]
    instruction: Mapped[str | None]
    answer: Mapped[str | None]
    files: Mapped[list[str]] = mapped_column(JSON)
    grade: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    comment: Mapped[str | None]
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DraftRow(Timestamps, Base):
    __tablename__ = "homework_drafts"
    homework_id: Mapped[UUID] = mapped_column(
        ForeignKey("homework.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    text: Mapped[str]
    files: Mapped[list[str]] = mapped_column(JSON)


class HomeworkFileRow(Base):
    __tablename__ = "homework_files"
    __table_args__ = (
        UniqueConstraint("issue_id", "material_id", name="uq_homework_material"),
        Index("ix_homework_file_material", "material_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    issue_id: Mapped[UUID] = mapped_column(ForeignKey("homework.id", ondelete="CASCADE"))
    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id", ondelete="CASCADE"))
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


homework_facts = select(
    HomeworkRow.id,
    HomeworkRow.batch_id,
    HomeworkRow.tutor_id,
    HomeworkRow.student_id,
    HomeworkRow.connection_id,
    HomeworkRow.lesson_id,
    HomeworkRow.title,
    HomeworkRow.assigned_at,
    HomeworkRow.due_at,
    HomeworkRow.status,
    HomeworkRow.first_submitted_at,
    HomeworkRow.submitted_at,
    HomeworkRow.graded_at,
    HomeworkRow.grade,
    HomeworkRow.grading,
    HomeworkRow.maximum,
    HomeworkRow.changed_at,
    HomeworkRow.completion,
    HomeworkRow.version,
).subquery("homework_facts")

homework_events = select(
    HomeworkEventRow.id,
    HomeworkEventRow.homework_id,
    HomeworkEventRow.kind,
    HomeworkEventRow.occurred_at,
    HomeworkEventRow.actor_id,
).subquery("homework_events")

assets = (
    select(
        HomeworkFileRow.id,
        HomeworkFileRow.issue_id,
        HomeworkFileRow.material_id,
        HomeworkFileRow.linked_at,
        HomeworkRow.tutor_id,
        HomeworkRow.student_id,
        HomeworkRow.connection_id,
        HomeworkRow.pending,
    )
    .join(HomeworkRow, HomeworkRow.id == HomeworkFileRow.issue_id)
    .where(HomeworkRow.status != "cancelled")
    .subquery("homework_assets")
)

"""Версии авторских документов, назначения и подтверждённые ответы."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, Index, UniqueConstraint, literal, select, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


class AssessmentRow(Timestamps, Base):
    __tablename__ = "assessments"
    __table_args__ = (Index("ix_assessments_tutor", "tutor_id", "deleted_at"),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tutor_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    version_id: Mapped[UUID]
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VersionRow(Base):
    __tablename__ = "assessment_versions"
    __table_args__ = (Index("ix_assessment_versions_owner", "tutor_id", "assessment_id"),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tutor_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    assessment_id: Mapped[UUID] = mapped_column(ForeignKey("assessments.id", ondelete="CASCADE"))
    previous_id: Mapped[UUID | None]
    kind: Mapped[str]
    title: Mapped[str]
    instruction: Mapped[str]
    subject: Mapped[str | None]
    tags: Mapped[list[str]] = mapped_column(JSON)
    cards: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    incomplete: Mapped[list[int]] = mapped_column(JSON)
    duplicates: Mapped[list[int]] = mapped_column(JSON)
    duration: Mapped[int | None]
    exam_revision: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class IssueRow(Timestamps, Base):
    __tablename__ = "assessment_issues"
    __table_args__ = (
        UniqueConstraint("batch_id", "student_id", name="uq_assessment_recipient"),
        Index("ix_assessment_issue_version", "version_id"),
        Index("ix_assessment_issue_tutor", "tutor_id", "student_id", "issued_at"),
        Index("ix_assessment_issue_connection", "connection_id", "issued_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    batch_id: Mapped[UUID]
    tutor_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    student_id: Mapped[UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"))
    connection_id: Mapped[UUID] = mapped_column(
        ForeignKey("student_connections.id", ondelete="CASCADE")
    )
    lesson_id: Mapped[UUID | None] = mapped_column(ForeignKey("lessons.id", ondelete="SET NULL"))
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("assessment_versions.id", ondelete="CASCADE")
    )
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    limit: Mapped[int]
    duration: Mapped[int | None]
    revision: Mapped[int]


class AssetRow(Base):
    __tablename__ = "assessment_assets"
    issue_id: Mapped[UUID] = mapped_column(
        ForeignKey("assessment_issues.id", ondelete="CASCADE"), primary_key=True
    )
    material_id: Mapped[UUID] = mapped_column(
        ForeignKey("materials.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class AttemptRow(Timestamps, Base):
    __tablename__ = "assessment_attempts"
    __table_args__ = (
        UniqueConstraint("issue_id", "number", name="uq_assessment_attempt"),
        Index(
            "uq_assessment_active",
            "issue_id",
            unique=True,
            postgresql_where=text("submitted_at IS NULL AND stopped_at IS NULL"),
            sqlite_where=text("submitted_at IS NULL AND stopped_at IS NULL"),
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    issue_id: Mapped[UUID] = mapped_column(ForeignKey("assessment_issues.id", ondelete="CASCADE"))
    number: Mapped[int]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    timer_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_points: Mapped[float]
    score: Mapped[float | None]
    answers: Mapped[dict[str, Any]] = mapped_column(JSON)
    grades: Mapped[dict[str, Any]] = mapped_column(JSON)
    revision: Mapped[int]
    comment: Mapped[str | None]


class KeyRow(Timestamps, Base):
    __tablename__ = "assessment_keys"
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("assessment_versions.id", ondelete="CASCADE"), primary_key=True
    )
    keys: Mapped[dict[str, Any]] = mapped_column(JSON)


versions = select(
    VersionRow.id,
    VersionRow.assessment_id,
    VersionRow.tutor_id,
    VersionRow.title,
    VersionRow.subject,
    VersionRow.tags,
    VersionRow.exam_revision,
).subquery("assessment_versions_public")
issues = select(
    IssueRow.id,
    IssueRow.tutor_id,
    IssueRow.student_id,
    IssueRow.connection_id,
    IssueRow.lesson_id,
    IssueRow.batch_id,
    IssueRow.version_id,
    IssueRow.issued_at,
    IssueRow.due_at,
    IssueRow.cancelled_at,
    IssueRow.corrected_at,
    IssueRow.limit,
    IssueRow.duration,
).subquery("assessment_issues_public")
attempts = select(
    AttemptRow.id,
    AttemptRow.issue_id,
    AttemptRow.number,
    AttemptRow.started_at,
    AttemptRow.timer_at,
    AttemptRow.submitted_at,
    AttemptRow.stopped_at,
    AttemptRow.score,
    AttemptRow.max_points,
    AttemptRow.graded_at,
).subquery("assessment_attempts_public")
assets = (
    select(
        AssetRow.issue_id,
        AssetRow.material_id,
        IssueRow.connection_id,
        literal(False).label("pending"),
    )
    .join(IssueRow, IssueRow.id == AssetRow.issue_id)
    .where(IssueRow.cancelled_at.is_(None))
    .subquery("assessment_assets_public")
)


class TagRow(Base):
    __tablename__ = "assessment_tags"
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("assessment_versions.id", ondelete="CASCADE"), primary_key=True
    )
    value: Mapped[str] = mapped_column(primary_key=True, index=True)


class CorrectionRow(Timestamps, Base):
    __tablename__ = "assessment_corrections"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tutor_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    results: Mapped[dict[str, str]] = mapped_column(JSON)

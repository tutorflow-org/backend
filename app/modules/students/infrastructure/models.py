"""Карточки учеников с отдельным ключом владельца."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    select,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


class StudentRow(Timestamps, Base):
    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint("tutor_id", "id", name="uq_students_tutor_id"),
        CheckConstraint("duration BETWEEN 1 AND 720", name="ck_students_duration"),
        CheckConstraint("price BETWEEN 0 AND 999999", name="ck_students_price"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tutor_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    duration: Mapped[int | None]
    price: Mapped[int | None]
    contacts: Mapped[bytes | None]
    guardian: Mapped[bytes | None]
    notes: Mapped[bytes | None]
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


student_directory = select(
    StudentRow.id, StudentRow.tutor_id, StudentRow.name, StudentRow.archived_at
).subquery("student_directory")


class ConnectionRow(Timestamps, Base):
    __tablename__ = "student_connections"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tutor_id", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        CheckConstraint(
            "(connected_at IS NULL) = (account_id IS NULL)", name="ck_connections_account"
        ),
        Index(
            "uq_current_student",
            "student_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
            sqlite_where=text("revoked_at IS NULL"),
        ),
        Index(
            "uq_current_account",
            "account_id",
            "tutor_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
            sqlite_where=text("revoked_at IS NULL"),
        ),
        Index("ix_student_history", "student_id", "connected_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tutor_id: Mapped[UUID]
    student_id: Mapped[UUID]
    token_hash: Mapped[bytes | None] = mapped_column(unique=True)
    encrypted_token: Mapped[bytes | None]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    account_id: Mapped[UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


learning_directory = (
    select(
        StudentRow.id,
        StudentRow.name,
        StudentRow.tutor_id,
        StudentRow.archived_at,
        ConnectionRow.account_id,
        ConnectionRow.expires_at,
    )
    .outerjoin(
        ConnectionRow,
        (ConnectionRow.student_id == StudentRow.id)
        & (ConnectionRow.tutor_id == StudentRow.tutor_id)
        & ConnectionRow.revoked_at.is_(None),
    )
    .subquery("learning_directory")
)

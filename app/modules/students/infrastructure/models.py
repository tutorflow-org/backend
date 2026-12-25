"""Карточки учеников с отдельным ключом владельца."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, select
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
    notes: Mapped[bytes | None]
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


student_directory = select(
    StudentRow.id, StudentRow.tutor_id, StudentRow.name, StudentRow.archived_at
).subquery("student_directory")

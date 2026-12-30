"""Одна копия содержимого и независимые права на каждую передачу."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


class MaterialRow(Timestamps, Base):
    __tablename__ = "materials"
    __table_args__ = (
        UniqueConstraint("tutor_id", "id", name="uq_material_owner"),
        Index("ix_material_expiry", "expires_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tutor_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    filename: Mapped[str]
    title: Mapped[str]
    kind: Mapped[str] = mapped_column(String(32))
    size: Mapped[int]
    data: Mapped[bytes | None] = mapped_column(deferred=True)
    library: Mapped[bool]
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TransferRow(Timestamps, Base):
    __tablename__ = "material_transfers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tutor_id", "material_id"], ["materials.tutor_id", "materials.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["tutor_id", "student_id"], ["students.tutor_id", "students.id"], ondelete="CASCADE"
        ),
        Index("ix_transfer_connection", "connection_id", "sent_at"),
        Index("ix_transfer_material", "material_id"),
        Index("ix_transfer_lesson", "lesson_id"),
        UniqueConstraint("batch_id", "material_id", name="uq_batch_material"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    batch_id: Mapped[UUID]
    material_id: Mapped[UUID]
    tutor_id: Mapped[UUID]
    student_id: Mapped[UUID]
    lesson_id: Mapped[UUID | None] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"))
    connection_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("student_connections.id", ondelete="CASCADE")
    )
    title: Mapped[str]
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ObjectRow(Base):
    __tablename__ = "material_objects"
    last_failure: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    id: Mapped[UUID] = mapped_column(primary_key=True)
    material_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("materials.id", ondelete="SET NULL"), unique=True
    )

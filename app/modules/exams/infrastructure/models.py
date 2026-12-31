"""Проверенные редакции банка и основание их использования."""

from datetime import date
from uuid import UUID

from sqlalchemy import Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


class SourceRow(Timestamps, Base):
    __tablename__ = "exam_sources"
    __table_args__ = (
        UniqueConstraint("code", "revision", name="uq_exam_code_revision"),
        Index("ix_exam_position", "active", "position"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    code: Mapped[str]
    revision: Mapped[str]
    position: Mapped[int]
    content: Mapped[str]
    passage: Mapped[str | None]
    source: Mapped[str]
    checked_on: Mapped[date]
    basis: Mapped[str]
    active: Mapped[bool]

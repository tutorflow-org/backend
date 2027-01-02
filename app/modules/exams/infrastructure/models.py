"""Проверенные редакции банка и основание их использования."""

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


class SourceRow(Timestamps, Base):
    __tablename__ = "exam_sources"
    __table_args__ = (
        UniqueConstraint("template", "code", "revision", name="uq_exam_template_code_revision"),
        Index("ix_exam_position", "template", "active", "position"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    template: Mapped[str] = mapped_column(server_default="ru-2027")
    presentation: Mapped[dict[str, Any]] = mapped_column(JSON, server_default="{}")
    answer_keys: Mapped[list[str]] = mapped_column(JSON, server_default="[]")
    code: Mapped[str]
    revision: Mapped[str]
    position: Mapped[int]
    content: Mapped[str]
    passage: Mapped[str | None]
    source: Mapped[str]
    checked_on: Mapped[date]
    basis: Mapped[str]
    active: Mapped[bool]

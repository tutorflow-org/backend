"""Параметры авторского документа, назначения, ответа и оценки."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from .ports import Data


@dataclass(frozen=True, slots=True)
class Document:
    title: str
    cards: list[Data]
    kind: str = "test"
    instruction: str = ""
    subject: str | None = None
    tags: list[str] = field(default_factory=list[str])
    exam_revision: str | None = None
    duration: int | None = None


@dataclass(frozen=True, slots=True)
class Assign:
    version_id: UUID
    recipients: tuple[tuple[UUID, UUID], ...]
    lesson_id: UUID | None
    due_at: datetime | None
    limit: int
    duration: int | None


@dataclass(frozen=True, slots=True)
class Adjust:
    revision: int
    due_at: datetime | None
    limit: int
    duration: int | None


@dataclass(frozen=True, slots=True)
class Answer:
    revision: int
    answer: Data | None


@dataclass(frozen=True, slots=True)
class Grade:
    revision: int
    position: int | None
    points: float | None
    comment: str | None


@dataclass(frozen=True, slots=True)
class Recheck:
    version_id: UUID
    position: int
    keys: list[str]

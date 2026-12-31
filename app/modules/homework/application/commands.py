"""Команды выдачи, обновления, сдачи и проверки задания."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from .ports import Answer, Recipient


@dataclass(frozen=True, slots=True)
class Content:
    title: str
    instruction: str
    files: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class Assignment:
    recipients: tuple[Recipient, ...]
    content: Content
    lesson_id: UUID | None
    due_at: datetime | None
    completion: str
    grading: str | None
    maximum: Decimal | None


@dataclass(frozen=True, slots=True)
class Edit:
    version: UUID
    content: Content


@dataclass(frozen=True, slots=True)
class Submit:
    version: UUID
    answer: Answer


@dataclass(frozen=True, slots=True)
class Grade:
    version: UUID
    grade: Decimal
    comment: str | None


@dataclass(frozen=True, slots=True)
class Return:
    version: UUID
    comment: str | None
    due_at: datetime | None


@dataclass(frozen=True, slots=True)
class Deadline:
    version: UUID
    due_at: datetime | None


@dataclass(frozen=True, slots=True)
class Cancel:
    version: UUID

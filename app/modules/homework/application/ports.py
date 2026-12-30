"""Данные учебной работы и контракт транзакции владельца."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Recipient:
    student_id: UUID
    connection_id: UUID | None


@dataclass(frozen=True, slots=True)
class RecipientState:
    student_id: UUID
    connection_id: UUID | None
    archived: bool


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    files: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class Record:
    id: UUID
    batch_id: UUID
    tutor_id: UUID
    student_id: UUID
    connection_id: UUID | None
    lesson_id: UUID | None
    title: str
    instruction: str
    files: tuple[UUID, ...]
    completion: str
    grading: str
    maximum: Decimal | None
    assigned_at: datetime
    due_at: datetime | None
    version: UUID
    changed_at: datetime
    status: str = "assigned"
    first_submitted_at: datetime | None = None
    submitted_at: datetime | None = None
    graded_at: datetime | None = None
    grade: Decimal | None = None
    archived: bool = False
    disconnected: bool = False


@dataclass(frozen=True, slots=True)
class Event:
    id: UUID
    kind: str
    occurred_at: datetime
    actor_id: UUID | None
    title: str | None = None
    instruction: str | None = None
    answer: str | None = None
    files: tuple[UUID, ...] = ()
    grade: Decimal | None = None
    comment: str | None = None
    due_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Details:
    work: Record
    events: list[Event]
    draft: Answer | None


@dataclass(frozen=True, slots=True)
class Selection:
    student_id: UUID | None = None
    lesson_id: UUID | None = None
    batch_id: UUID | None = None
    status: str | None = None
    active_only: bool = False


class Repository(Protocol):
    async def recipients(
        self, students: list[UUID], lesson: UUID | None
    ) -> list[RecipientState]: ...

    async def reserve(self, items: tuple[UUID, ...], now: datetime) -> bool: ...

    async def insert(self, works: list[Record]) -> None: ...

    async def find(self, item: UUID, student: bool, lock: bool = False) -> Record | None: ...

    async def list_homework(
        self, student: bool, criteria: Selection, offset: int, limit: int
    ) -> list[Record]: ...

    async def history(self, item: UUID) -> list[Event]: ...

    async def draft(self, item: UUID) -> Answer | None: ...

    async def save_draft(self, item: UUID, answer: Answer | None) -> None: ...

    async def save(self, work: Record, events: list[Event]) -> None: ...

    async def file(self, owner: UUID, file: UUID) -> tuple[str, str, bytes] | None: ...


class Transaction(Protocol):
    @property
    def repository(self) -> Repository: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[Transaction]]

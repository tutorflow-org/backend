"""Данные карточек и операции в пределах кабинета одного репетитора."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class StudentSummary:
    id: UUID
    name: str
    duration: int | None
    price: int | None


@dataclass(frozen=True, slots=True)
class StudentCard(StudentSummary):
    contacts: str | None = field(repr=False)
    notes: str | None = field(repr=False)
    archived_at: datetime | None = None


class CalendarImpact(Protocol):
    @property
    def has_history(self) -> bool: ...

    @property
    def upcoming(self) -> list[tuple[datetime, datetime]]: ...

    @property
    def weekdays(self) -> list[int]: ...

    @property
    def payments(self) -> list[int]: ...

    @property
    def conflicts(self) -> list[tuple[datetime, datetime]]: ...

    @property
    def revision(self) -> str: ...


class StudentCalendar(Protocol):
    async def inspect(
        self, student_id: UUID, archived_at: datetime | None, now: datetime
    ) -> CalendarImpact: ...

    async def change_visibility(
        self, student_id: UUID, archived_at: datetime | None, now: datetime
    ) -> None: ...


class StudentRepository(Protocol):
    @property
    def calendar(self) -> StudentCalendar: ...

    async def update(self, card: StudentCard, fields: set[str]) -> None: ...

    async def delete(self, student_id: UUID) -> None: ...

    def add(self, card: StudentCard) -> None: ...

    async def find(self, student_id: UUID) -> StudentCard | None: ...

    async def list_students(
        self, offset: int, limit: int, archived: bool
    ) -> list[StudentSummary]: ...


class UnitOfWork(Protocol):
    @property
    def repository(self) -> StudentRepository: ...

    async def lock(self) -> None: ...

    async def commit_projection(self) -> None: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[UnitOfWork]]

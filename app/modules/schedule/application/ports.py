"""Представления записей и операции расписания одного репетитора."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Slot:
    id: UUID
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True, slots=True)
class LessonRecord(Slot):
    student_id: UUID
    student_name: str
    price: int
    status: str
    paid_on: date | None
    payment_version: UUID | None
    series_id: UUID | None
    series_index: int | None
    series_timezone: str | None


class LessonRepository(Protocol):
    async def find_student_name(self, student_id: UUID) -> str | None: ...

    async def candidates(self, start: datetime, end: datetime) -> list[Slot]: ...

    async def find(self, lesson_id: UUID) -> LessonRecord | None: ...

    def add(self, lesson: LessonRecord) -> None: ...

    async def following(self, series_id: UUID, index: int) -> list[LessonRecord]: ...

    async def update_lessons(self, lessons: list[LessonRecord]) -> None: ...

    async def set_status(self, lesson_id: UUID, status: str) -> None: ...

    async def list_lessons(
        self,
        start: datetime | None,
        end: datetime | None,
        student_id: UUID | None,
        offset: int,
        limit: int,
    ) -> list[LessonRecord]: ...


class UnitOfWork(Protocol):
    @property
    def repository(self) -> LessonRepository: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[UnitOfWork]]

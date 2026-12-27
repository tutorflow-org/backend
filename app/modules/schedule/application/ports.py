"""Данные расписания и операции хранилища одного репетитора."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class StudentLesson:
    topic: str | None = field(default=None, kw_only=True)
    id: UUID
    starts_at: datetime
    ends_at: datetime
    status: str


@dataclass(frozen=True, slots=True)
class StudentSeries:
    topic: str | None = field(default=None, kw_only=True)
    id: UUID
    timezone: str
    starts_at: time
    days: tuple[int, ...]
    generated_until: date
    duration: int
    next_index: int
    excluded: frozenset[date]


@dataclass(frozen=True, slots=True)
class Slot:
    id: UUID
    starts_at: datetime
    ends_at: datetime
    series_id: UUID | None = field(default=None, kw_only=True, compare=False)
    conflict_student: str | None = field(default=None, kw_only=True, compare=False)


@dataclass(frozen=True, slots=True)
class Series:
    topic: str | None = field(default=None, kw_only=True)
    id: UUID
    student_id: UUID
    timezone: str
    starts_on: date
    starts_at: time
    days: tuple[int, ...]
    until: date | None
    generated_until: date
    duration: int
    price: int
    next_index: int = 0
    excluded: frozenset[date] = frozenset()


@dataclass(frozen=True, slots=True)
class LessonRecord(Slot):
    topic: str | None = field(default=None, kw_only=True)
    student_id: UUID
    student_name: str
    price: int
    status: str
    paid_on: date | None
    payment_version: UUID | None
    series_index: int | None
    series_date: date | None
    series: Series | None
    is_exception: bool
    archived_at: datetime | None
    revision: UUID | None


class LessonRepository(Protocol):
    async def find_student_name(self, student_id: UUID) -> str | None: ...

    async def candidates(self, start: datetime, end: datetime) -> list[Slot]: ...

    async def find(self, lesson_id: UUID) -> LessonRecord | None: ...

    def add(self, lesson: LessonRecord) -> None: ...

    async def following(self, series_id: UUID, start: date) -> list[LessonRecord]: ...

    async def open_series(self, through: date) -> list[Series]: ...

    async def save_series(self, series: Series) -> None: ...

    async def remove_empty_series(self, series_id: UUID) -> None: ...

    async def update_lessons(self, lessons: list[LessonRecord]) -> None: ...

    async def delete_lessons(self, ids: list[UUID]) -> None: ...

    async def clear_payment(self, lesson_id: UUID) -> None: ...

    async def flush(self) -> None: ...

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

    async def lock(self) -> None: ...

    async def commit_projection(self) -> None: ...

    async def commit(self, result_id: UUID) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[UnitOfWork]]

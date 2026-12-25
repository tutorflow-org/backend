"""Представления записей и операции расписания одного репетитора."""

from dataclasses import dataclass
from datetime import datetime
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


class LessonRepository(Protocol):
    async def find_student_name(self, student_id: UUID) -> str | None: ...

    async def overlaps(self, start: datetime, end: datetime) -> list[Slot]: ...

    async def find(self, lesson_id: UUID) -> LessonRecord | None: ...

    def add(self, lesson: LessonRecord) -> None: ...

    async def set_status(self, lesson_id: UUID, status: str) -> None: ...

    async def list_lessons(
        self,
        start: datetime | None,
        end: datetime | None,
        student_id: UUID | None,
        offset: int,
        limit: int,
    ) -> list[LessonRecord]: ...

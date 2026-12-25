"""Данные карточек и операции в пределах кабинета одного репетитора."""

from dataclasses import dataclass, field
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


class StudentRepository(Protocol):
    def add(self, card: StudentCard) -> None: ...

    async def find(self, student_id: UUID) -> StudentCard | None: ...

    async def list_students(self, offset: int, limit: int) -> list[StudentSummary]: ...

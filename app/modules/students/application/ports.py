"""Данные карточек и операции в пределах кабинета одного репетитора."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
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


class UnitOfWork(Protocol):
    @property
    def repository(self) -> StudentRepository: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[UnitOfWork]]

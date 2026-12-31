"""Данные отчёта, результаты и транзакция чтения прогресса."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Fact:
    id: UUID
    title: str
    status: str
    due_at: datetime | None
    grade: float | None
    maximum: float | None
    grading: str
    version_id: UUID | None = None
    attempt: int | None = None
    issue_id: UUID | None = None
    review_positions: tuple[int, ...] = ()
    skipped_positions: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Snapshot:
    id: UUID
    student_id: UUID
    name: str
    start: date
    end: date
    comment: str
    lines: list[str]
    created_at: datetime
    expires_at: datetime | None = None
    generation: UUID | None = None


@dataclass(frozen=True, slots=True)
class History:
    id: UUID
    student_id: UUID | None
    closed_at: datetime
    lessons: list[str]
    results: list[dict[str, str | None]]
    files: list[str]


class Repository(Protocol):
    async def histories(self, offset: int, limit: int) -> list[History]: ...

    async def erase(self, item: UUID) -> bool: ...

    async def facts(
        self, subject: UUID, learner: bool, start: datetime, end: datetime
    ) -> tuple[int, int, list[Fact]] | None: ...

    async def save(self, report: Snapshot) -> None: ...

    async def read(self, item: UUID, public: bool = False) -> Snapshot | None: ...

    async def list_reports(self, student: UUID, limit: int, offset: int) -> list[Snapshot]: ...

    async def share(self, item: UUID, generation: UUID | None, until: datetime | None) -> None: ...


class Transaction(Protocol):
    @property
    def repository(self) -> Repository: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[Transaction]]

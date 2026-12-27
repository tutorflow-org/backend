"""Чтение уроков и запись отметки в пределах одного кабинета."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class PaymentRecord:
    lesson_id: UUID
    price: int
    paid_on: date | None
    version: UUID | None


@dataclass(frozen=True, slots=True)
class Entry:
    lesson_id: UUID
    student_id: UUID
    student_name: str
    starts_at: datetime
    price: int
    paid_on: date | None
    read_only: bool


@dataclass(frozen=True, slots=True)
class Ledger:
    total: int
    count: int
    items: list[Entry]


@dataclass(frozen=True, slots=True)
class UnpaidLessons:
    status: str
    minimum_price: int


class PaymentRepository(Protocol):
    async def daily_receipts(self, start: date, end: date) -> list[tuple[date, int]]: ...

    async def expected(
        self, start: datetime, end: datetime, now: datetime
    ) -> list[tuple[UUID, str, datetime, int, str]]: ...

    async def find(self, lesson_id: UUID) -> PaymentRecord | None: ...

    async def save(self, record: PaymentRecord) -> None: ...

    async def list_entries(
        self, selection: tuple[date, date] | UnpaidLessons, offset: int, limit: int
    ) -> Ledger: ...


class UnitOfWork(Protocol):
    @property
    def repository(self) -> PaymentRepository: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[UnitOfWork]]

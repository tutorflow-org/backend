"""Данные ленты, параметры напоминаний и атомарная запись прочтения."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Notice:
    id: UUID
    kind: str
    created_at: datetime
    lesson_id: UUID | None
    starts_at: datetime | None
    original_start: datetime | None
    count: int | None
    days: list[int] | None
    read: bool
    homework_id: UUID | None
    assessment_id: UUID | None
    due_at: datetime | None


@dataclass(frozen=True, slots=True)
class Inbox:
    unread: int
    items: list[Notice]


@dataclass(frozen=True, slots=True)
class Preferences:
    day: bool = True
    hour: bool = True
    assignment_day: bool = True


@dataclass(frozen=True, slots=True)
class Reminder:
    account: UUID
    connection: UUID | None
    lesson: UUID
    start: datetime
    available: datetime
    day: datetime | None
    hour: datetime | None


@dataclass(frozen=True, slots=True)
class Deadline:
    account: UUID
    connection: UUID
    work_id: UUID
    due_at: datetime
    available: datetime


@dataclass(frozen=True, slots=True)
class Due:
    target: Reminder
    kind: str
    instant: datetime


class Repository(Protocol):
    async def inbox(self, offset: int, limit: int, unread: bool, now: datetime) -> Inbox: ...

    async def read(self, item: UUID | None, now: datetime) -> bool: ...

    async def settings(self) -> Preferences: ...

    async def configure(self, prefs: Preferences, now: datetime) -> None: ...

    async def candidates(self, now: datetime, until: datetime) -> list[Reminder]: ...

    async def deadlines(self, now: datetime, until: datetime) -> list[Deadline]: ...

    async def remind(self, pending: list[Due], work: list[tuple[Deadline, datetime]]) -> None: ...


class Transaction(Protocol):
    @property
    def repository(self) -> Repository: ...

    async def lock(self) -> None: ...

    async def commit_projection(self) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[Transaction]]

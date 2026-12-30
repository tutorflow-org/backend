"""Контракты хранения учебных материалов и их передач."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Destination:
    connection_id: UUID | None
    archived: bool
    lesson_visible: bool


@dataclass(frozen=True, slots=True)
class FileData:
    filename: str
    kind: str
    data: bytes


@dataclass(frozen=True, slots=True)
class Usage:
    id: UUID
    batch_id: UUID
    student_id: UUID | None
    student_name: str | None
    lesson_id: UUID | None
    starts_at: datetime | None
    sent_at: datetime | None
    closed: bool
    title: str
    homework_id: UUID | None


@dataclass(frozen=True, slots=True)
class Material:
    id: UUID
    title: str
    kind: str
    size: int
    library: bool
    deleted: bool
    tutor_name: str | None
    uses: list[Usage]


@dataclass(frozen=True, slots=True)
class MaterialFilter:
    lesson_id: UUID | None = None
    student_id: UUID | None = None
    material_id: UUID | None = None
    batch_id: UUID | None = None
    scope: Literal["all", "library", "sent"] = "all"
    search: str | None = None


class Repository(Protocol):
    async def usage(self) -> int: ...

    async def stage(self, item: UUID, file: FileData, now: datetime) -> None: ...

    async def destination(self, student: UUID, lesson: UUID | None) -> Destination | None: ...

    async def publish(
        self,
        items: tuple[UUID, ...],
        student: UUID,
        lesson: UUID | None,
        connection: UUID | None,
        batch: UUID,
        now: datetime,
        deliver: bool,
    ) -> bool: ...

    async def update_library(
        self, item: UUID, library: bool, title: str | None, now: datetime
    ) -> bool: ...

    async def in_use(self, item: UUID) -> bool: ...

    async def active_uses(self, item: UUID, student: UUID | None) -> set[UUID] | None: ...

    async def remove(
        self, item: UUID, uses: set[UUID], everywhere: bool, now: datetime
    ) -> None: ...

    async def list_materials(
        self, received: bool, offset: int, limit: int, criteria: MaterialFilter
    ) -> list[Material]: ...

    async def content(self, item: UUID, usage: UUID | None) -> FileData | None: ...


class UnitOfWork(Protocol):
    @property
    def repository(self) -> Repository: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[UnitOfWork]]

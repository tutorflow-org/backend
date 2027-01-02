"""Данные версий и попыток, границы хранилища и транзакции."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID


type Data = dict[str, Any]
type File = tuple[str, str, bytes]


@dataclass(frozen=True, slots=True)
class Header:
    id: UUID
    assessment_id: UUID
    tutor_id: UUID
    kind: str
    title: str
    instruction: str
    subject: str | None
    tags: list[str]
    count: int
    incomplete: list[int]
    duplicates: list[int]
    exam_revision: str | None
    duration: int | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Version:
    id: UUID
    assessment_id: UUID
    tutor_id: UUID
    kind: str
    title: str
    instruction: str
    subject: str | None
    tags: list[str]
    cards: list[Data]
    incomplete: list[int]
    duplicates: list[int]
    exam_revision: str | None
    duration: int | None
    created_at: datetime
    previous_id: UUID | None = None

    @property
    def count(self) -> int:
        return len(self.cards)


@dataclass(frozen=True, slots=True)
class Issue:
    id: UUID
    batch_id: UUID
    tutor_id: UUID
    student_id: UUID
    connection_id: UUID
    lesson_id: UUID | None
    version_id: UUID
    issued_at: datetime
    due_at: datetime | None
    limit: int
    duration: int | None
    cancelled_at: datetime | None = None
    corrected_at: datetime | None = None
    revision: int = 1


@dataclass(frozen=True, slots=True)
class Attempt:
    id: UUID
    issue_id: UUID
    number: int
    started_at: datetime
    timer_at: datetime | None
    max_points: float
    submitted_at: datetime | None = None
    stopped_at: datetime | None = None
    answers: Data = field(default_factory=dict[str, Any])
    grades: Data = field(default_factory=dict[str, Any])
    score: float | None = None
    graded_at: datetime | None = None
    comment: str | None = None
    revision: int = 1


@dataclass(frozen=True, slots=True)
class Access:
    issue: Issue
    archived: bool
    account_id: UUID | None


class Repository(Protocol):
    async def current(self, assessment: UUID) -> Version | None: ...

    async def version(self, version: UUID, *, bank: bool = False) -> Version | None: ...

    async def catalog(
        self,
        kind: str | None,
        search: str | None,
        tag: str | None,
        subject: str | None,
        offset: int,
        limit: int,
    ) -> list[Header]: ...

    async def publish(self, version: Version, *, bank: bool) -> None: ...

    async def delete(self, assessment: UUID, now: datetime) -> None: ...

    async def external(self, identifier: UUID) -> Data | None: ...

    async def recipients(self, pairs: dict[UUID, UUID], lesson: UUID | None) -> bool: ...

    async def reserve(self, owner: UUID, files: tuple[UUID, ...], now: datetime) -> bool: ...

    async def content(self, owner: UUID, item: UUID) -> File | None: ...

    async def add_issues(self, issues: list[Issue], files: tuple[UUID, ...]) -> None: ...

    async def update_issue(self, issue: Issue, files: tuple[UUID, ...] | None = None) -> None: ...

    async def access(self, issue: UUID, *, student: bool) -> Access | None: ...

    async def list_issues(
        self,
        student: bool,
        offset: int,
        limit: int,
        batch_id: UUID | None,
        student_id: UUID | None,
        attention_at: datetime | None,
    ) -> list[tuple[Access, Header]]: ...

    async def progress(self, ids: list[UUID]) -> dict[UUID, Data]: ...

    async def record_correction(self, identifier: UUID, results: dict[str, str]) -> None: ...

    async def correction(self, identifier: UUID) -> dict[str, str]: ...

    async def attempts(self, issue: UUID) -> list[Attempt]: ...

    async def insert_attempt(self, attempt: Attempt) -> None: ...

    async def update_attempt(self, attempt: Attempt) -> None: ...

    async def due(self, now: datetime) -> list[tuple[UUID, UUID]]: ...

    async def by_version(self, version: UUID) -> list[tuple[Issue, Attempt]]: ...

    async def keys(self, version: UUID) -> Data: ...

    async def save_keys(self, version: UUID, keys: Data) -> None: ...

    async def editable(self, source: UUID) -> list[tuple[Issue, Version, bool]]: ...


class Transaction(Protocol):
    @property
    def repository(self) -> Repository: ...

    async def lock(self) -> None: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...

    async def commit_projection(self) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[Transaction]]

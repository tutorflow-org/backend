"""Данные карточек и операции в пределах кабинета одного репетитора."""

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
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
    guardian: str | None = field(default=None, repr=False, kw_only=True)
    notes: str | None = field(repr=False)
    archived_at: datetime | None = None


class CalendarImpact(Protocol):
    @property
    def has_history(self) -> bool: ...

    @property
    def upcoming(self) -> list[tuple[datetime, datetime]]: ...

    @property
    def weekdays(self) -> list[int]: ...

    @property
    def payments(self) -> list[int]: ...

    @property
    def conflicts(self) -> list[tuple[datetime, datetime]]: ...

    @property
    def revision(self) -> str: ...


class StudentCalendar(Protocol):
    async def inspect(
        self, student_id: UUID, archived_at: datetime | None, now: datetime
    ) -> CalendarImpact: ...

    async def change_visibility(
        self, student_id: UUID, archived_at: datetime | None, now: datetime
    ) -> None: ...


class StudentRepository(Protocol):
    @property
    def calendar(self) -> StudentCalendar: ...

    async def update(self, card: StudentCard, fields: set[str]) -> None: ...

    async def connection_history(self, student_id: UUID) -> tuple[UUID | None, bool]: ...

    async def revoke_pending(self, student_id: UUID, now: datetime) -> None: ...

    async def delete(self, student_id: UUID) -> None: ...

    def add(self, card: StudentCard) -> None: ...

    async def find(self, student_id: UUID) -> StudentCard | None: ...

    async def list_students(
        self, offset: int, limit: int, archived: bool
    ) -> list[StudentSummary]: ...


class UnitOfWork(Protocol):
    @property
    def repository(self) -> StudentRepository: ...

    async def lock(self) -> None: ...

    async def commit_projection(self) -> None: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[UnitOfWork]]


@dataclass(frozen=True, slots=True)
class Invitation:
    id: UUID
    tutor_id: UUID
    student_id: UUID
    expires_at: datetime
    account_id: UUID | None
    archived: bool
    token: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Membership:
    tutor_id: UUID
    student_id: UUID
    connected_at: datetime
    archived_at: datetime | None


@dataclass(frozen=True, slots=True)
class LessonSlot:
    topic: str | None = field(default=None, kw_only=True)
    id: UUID
    starts_at: datetime
    ends_at: datetime
    status: str


class ConnectionRepository(Protocol):
    async def card_is_archived(self, tutor_id: UUID, student_id: UUID) -> bool | None: ...

    async def current(self, tutor_id: UUID, student_id: UUID) -> Invitation | None: ...

    async def resolve(self, token: str, *, lock: bool) -> Invitation | None: ...

    async def has_account(self, tutor_id: UUID, account_id: UUID) -> bool: ...

    async def revoke(self, invitation_id: UUID, now: datetime) -> None: ...

    def issue(self, invitation: Invitation) -> None: ...

    async def connect(self, invitation: Invitation, account_id: UUID, now: datetime) -> None: ...

    async def names(self, ids: set[UUID]) -> dict[UUID, str]: ...

    async def memberships(self, account_id: UUID) -> list[Membership]: ...

    async def lessons(
        self, link: Membership, start: datetime, end: datetime, now: datetime
    ) -> list[LessonSlot]: ...

    async def next_lesson(self, link: Membership, now: datetime) -> LessonSlot | None: ...


class ConnectionTransaction(Protocol):
    @property
    def repository(self) -> ConnectionRepository: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


@dataclass(frozen=True, slots=True)
class StudentAccess:
    repository: ConnectionRepository
    commit: Callable[[], Awaitable[None]]


type OpenStudentAccess = Callable[[], AbstractAsyncContextManager[StudentAccess]]
type ConnectionTransactions = Callable[[UUID], AbstractAsyncContextManager[ConnectionTransaction]]

"""Записи переписки и границы единой транзакции обращения."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Message:
    staff: bool
    text: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Ticket:
    id: UUID
    subject: str
    status: str
    updated_at: datetime
    owner: UUID
    request_id: UUID | None
    messages: tuple[Message, ...] = ()


@dataclass(frozen=True, slots=True)
class Account:
    id: UUID
    email: str
    role: str
    blocked: bool
    bytes_used: int


@dataclass(frozen=True, slots=True)
class Action:
    actor: UUID
    target: UUID
    kind: str
    occurred_at: datetime


class Repository(Protocol):
    async def create(self, ticket: Ticket, message: Message) -> None: ...

    async def tickets(self, staff: bool, offset: int, limit: int) -> list[Ticket]: ...

    async def find(self, item: UUID, staff: bool, lock: bool) -> Ticket | None: ...

    async def append(self, item: UUID, message: Message, status: str) -> None: ...

    async def find_account(self, query: str | UUID) -> Account | None: ...

    async def manage(self, target: UUID, action: str) -> bool: ...

    def record(self, action: Action) -> None: ...

    async def history(self, offset: int, limit: int) -> list[Action]: ...


class Transaction(Protocol):
    @property
    def repository(self) -> Repository: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...

    async def commit_projection(self) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[Transaction]]

"""Интерфейс транзакции обучения в границах аккаунта."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol
from uuid import UUID


type Data = dict[str, Any]


class Repository(Protocol):
    async def profile(self) -> Data: ...

    async def directory(self, tutor: bool) -> list[Data]: ...

    async def deliveries(self, tutor: bool, ids: list[int] | None = None) -> list[Data]: ...

    async def put_profile(self, fields: Data) -> None: ...

    async def put_delivery(self, item: Data) -> None: ...


class Transaction(Protocol):
    @property
    def repository(self) -> Repository: ...

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


type TransactionFactory = Callable[[UUID], AbstractAsyncContextManager[Transaction]]

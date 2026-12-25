"""Граница операции владельца с защитой от повторного сохранения."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Protocol
from uuid import UUID


class UnitOfWork[R](Protocol):
    data: R

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None: ...

    async def commit(self, result_id: UUID) -> None: ...


type Transaction[R] = Callable[[UUID], AbstractAsyncContextManager[UnitOfWork[R]]]

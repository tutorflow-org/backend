"""Одна транзакция для связанных изменений в нескольких репозиториях."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Protocol

from .repositories import (
    AccountRepository,
    MaintenanceRepository,
    RegistrationRepository,
    SessionRepository,
)


class UnitOfWork(Protocol):
    maintenance: MaintenanceRepository
    accounts: AccountRepository
    registrations: RegistrationRepository
    sessions: SessionRepository

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


type TransactionFactory = Callable[[], AbstractAsyncContextManager[UnitOfWork]]

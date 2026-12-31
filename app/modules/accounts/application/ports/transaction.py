"""Одна транзакция для связанных изменений в нескольких репозиториях."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Protocol

from .photos import PhotoRepository
from .repositories import (
    AccountRepository,
    MaintenanceRepository,
    RegistrationRepository,
    SecurityRepository,
    SessionRepository,
)


class UnitOfWork(Protocol):
    photos: PhotoRepository
    maintenance: MaintenanceRepository
    accounts: AccountRepository
    registrations: RegistrationRepository
    security: SecurityRepository
    sessions: SessionRepository

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


type TransactionFactory = Callable[[], AbstractAsyncContextManager[UnitOfWork]]

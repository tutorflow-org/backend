"""Одна сессия SQLAlchemy на операцию с откатом незавершённой записи."""

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..application.ports import (
    AccountRepository,
    MaintenanceRepository,
    PhotoRepository,
    RegistrationRepository,
    SecurityRepository,
    SessionRepository,
    UnitOfWork,
)
from .repositories import (
    SqlAccounts,
    SqlMaintenance,
    SqlPhotos,
    SqlRegistrations,
    SqlSecurity,
    SqlSessions,
)


@dataclass(slots=True)
class SqlUnitOfWork:
    _session: AsyncSession
    photos: PhotoRepository
    maintenance: MaintenanceRepository
    accounts: AccountRepository
    registrations: RegistrationRepository
    security: SecurityRepository
    sessions: SessionRepository

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()


@asynccontextmanager
async def transaction(
    sessions: async_sessionmaker[AsyncSession],
    *,
    on_close: Callable[[AsyncSession, UUID, datetime], Awaitable[None]] | None = None,
    validate_invitation: Callable[[AsyncSession, str, datetime], Awaitable[bool]] | None = None,
) -> AsyncGenerator[UnitOfWork]:
    async with sessions() as session:
        unit = SqlUnitOfWork(
            session,
            maintenance=SqlMaintenance(session),
            photos=SqlPhotos(session),
            accounts=SqlAccounts(session, on_close),
            registrations=SqlRegistrations(session, validate_invitation),
            security=SqlSecurity(session),
            sessions=SqlSessions(session),
        )

        try:
            yield unit
        finally:
            if session.in_transaction():
                await unit.rollback()

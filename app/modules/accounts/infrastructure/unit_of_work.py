"""Одна сессия SQLAlchemy на операцию с откатом незавершённой записи."""

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..application.ports import (
    AccountRepository,
    MaintenanceRepository,
    RegistrationRepository,
    SecurityRepository,
    SessionRepository,
    UnitOfWork,
)
from .repositories import SqlAccounts, SqlMaintenance, SqlRegistrations, SqlSecurity, SqlSessions


@dataclass(slots=True)
class SqlUnitOfWork:
    _session: AsyncSession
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
    validate_invitation: Callable[[AsyncSession, str, datetime], Awaitable[bool]] | None = None,
) -> AsyncGenerator[UnitOfWork]:
    async with sessions() as session:
        unit = SqlUnitOfWork(
            session,
            maintenance=SqlMaintenance(session),
            accounts=SqlAccounts(session),
            registrations=SqlRegistrations(session, validate_invitation),
            security=SqlSecurity(session),
            sessions=SqlSessions(session),
        )

        try:
            yield unit
        finally:
            if session.in_transaction():
                await unit.rollback()

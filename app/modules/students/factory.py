"""Сборка хранилища и сервиса карточек учеников."""

import hmac
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import ConnectionService, OperationRejectedError, StudentService
from .application.ports import StudentAccess, StudentCalendar
from .infrastructure import ConnectionAdapters, PrivateFields, SqlConnections, SqlStudents


def private_fields(key: str | None, secret: str) -> PrivateFields:
    material = (
        bytes.fromhex(key)
        if key is not None
        else hmac.digest(secret.encode(), b"dev-students-v1", "sha256")
    )

    if len(material) != 32:
        raise ValueError("STUDENT_DATA_KEY должен содержать 32 байта в hex.")

    return PrivateFields(material)


def create_students(
    sessions: async_sessionmaker[AsyncSession],
    key: str | None,
    secret: str,
    now: Callable[[], datetime],
    calendar: Callable[[AsyncSession, UUID], StudentCalendar],
    adapters: ConnectionAdapters,
) -> tuple[StudentService, ConnectionService]:
    private = private_fields(key, secret)


    def repository(session: AsyncSession, tutor_id: UUID) -> SqlStudents:
        return SqlStudents(session, tutor_id, private, calendar(session, tutor_id))


    def connections(session: AsyncSession, _owner: UUID) -> SqlConnections:
        return SqlConnections(session, private, adapters)


    @asynccontextmanager
    async def open_access() -> AsyncGenerator[StudentAccess]:
        async with sessions() as session:
            yield StudentAccess(SqlConnections(session, private, adapters), session.commit)


    connection_service = ConnectionService(
        transactions(
            sessions,
            connections,
            secret.encode(),
            lambda: OperationRejectedError("command_conflict"),
        ),
        now,
        open_access,
    )

    return StudentService(
        transactions(
            sessions,
            repository,
            secret.encode(),
            lambda: OperationRejectedError("command_conflict"),
        ),
        now,
        secret.encode(),
    ), connection_service

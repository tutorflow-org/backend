"""Сборка хранилища и сервиса карточек учеников."""

import hmac
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import OperationRejectedError, StudentService
from .application.ports import StudentCalendar
from .infrastructure import PrivateFields, SqlStudents


def create_students(
    sessions: async_sessionmaker[AsyncSession],
    key: str | None,
    secret: str,
    now: Callable[[], datetime],
    calendar: Callable[[AsyncSession, UUID], StudentCalendar],
) -> StudentService:
    material = (
        bytes.fromhex(key)
        if key is not None
        else hmac.digest(secret.encode(), b"dev-students-v1", "sha256")
    )

    if len(material) != 32:
        raise ValueError("STUDENT_DATA_KEY должен содержать 32 байта в hex.")

    private = PrivateFields(material)


    def repository(session: AsyncSession, tutor_id: UUID) -> SqlStudents:
        return SqlStudents(session, tutor_id, private, calendar(session, tutor_id))


    return StudentService(
        transactions(
            sessions,
            repository,
            secret.encode(),
            lambda: OperationRejectedError("command_conflict"),
        ),
        now,
        secret.encode(),
    )

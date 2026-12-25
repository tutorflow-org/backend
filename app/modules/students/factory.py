"""Сборка хранилища и сервиса карточек учеников."""

import hmac
from functools import partial

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import OperationRejectedError, StudentService
from .infrastructure import PrivateFields, SqlStudents


def create_students(
    sessions: async_sessionmaker[AsyncSession], key: str | None, secret: str
) -> StudentService:
    material = (
        bytes.fromhex(key)
        if key is not None
        else hmac.digest(secret.encode(), b"dev-students-v1", "sha256")
    )

    if len(material) != 32:
        raise ValueError("STUDENT_DATA_KEY должен содержать 32 байта в hex.")

    repository = partial(SqlStudents, private=PrivateFields(material))

    return StudentService(
        transactions(
            sessions,
            repository,
            secret.encode(),
            lambda: OperationRejectedError("command_conflict"),
        )
    )

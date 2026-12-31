"""Сборка хранилища и операций над правами доступа."""

import asyncio
from collections.abc import Callable
from datetime import datetime
from functools import partial

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import MaterialError, MaterialService
from .infrastructure import Directory, SqlMaterials, identify


def create_materials(
    sessions: async_sessionmaker[AsyncSession],
    directory: Directory,
    secret: str,
    now: Callable[[], datetime],
    tutor_quota: int,
    student_quota: int,
) -> MaterialService:
    return MaterialService(
        transactions(
            sessions,
            partial(SqlMaterials, directory=directory),
            secret.encode(),
            lambda: MaterialError("command_conflict"),
        ),
        now,
        identify,
        asyncio.BoundedSemaphore(2),
        tutor_quota,
        student_quota,
    )

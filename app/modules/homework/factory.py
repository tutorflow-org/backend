"""Сборка сервиса заданий с транзакциями и адаптерами вложений."""

from collections.abc import Callable
from datetime import datetime
from functools import partial

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import HomeworkError, HomeworkService
from .infrastructure import Directory, SqlHomework


def create_homework(
    sessions: async_sessionmaker[AsyncSession],
    directory: Directory,
    secret: str,
    now: Callable[[], datetime],
) -> HomeworkService:
    return HomeworkService(
        transactions(
            sessions,
            partial(SqlHomework, directory=directory),
            secret.encode(),
            lambda: HomeworkError("command_conflict"),
        ),
        now,
    )

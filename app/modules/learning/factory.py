"""Сборка сервиса обучения с неизменяемым банком конкретного выпуска."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from uuid import UUID

from sqlalchemy import Subquery
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import InvalidChangeError, LearningService
from .domain import catalog
from .infrastructure import Fields, SqlLearning


def create_learning(
    sessions: async_sessionmaker[AsyncSession],
    secret: str,
    now: Callable[[], datetime],
    directory: Subquery,
    names: Callable[[AsyncSession, set[UUID]], Awaitable[dict[UUID, str]]],
    private: Fields,
) -> LearningService:
    def repository(session: AsyncSession, owner: UUID) -> SqlLearning:
        return SqlLearning(session, owner, directory, names, private)


    questions, variants = catalog()

    return LearningService(
        transactions(
            sessions, repository, secret.encode(), lambda: InvalidChangeError("command_conflict")
        ),
        now,
        questions,
        variants,
    )

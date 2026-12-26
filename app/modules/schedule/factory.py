"""Сборка расписания с доступом к проекции имён учеников."""

from collections.abc import Callable
from datetime import datetime
from functools import partial

from sqlalchemy import Subquery
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions
from app.modules.finance import clear_payment

from .application import LessonService, OperationRejectedError
from .infrastructure import SqlLessons


def create_schedule(
    sessions: async_sessionmaker[AsyncSession],
    students: Subquery,
    payments: Subquery,
    secret: str,
    now: Callable[[], datetime],
) -> LessonService:
    return LessonService(
        transactions(
            sessions,
            partial(SqlLessons, students=students, payments=payments, remove_payment=clear_payment),
            secret.encode(),
            lambda: OperationRejectedError("command_conflict"),
        ),
        now,
    )

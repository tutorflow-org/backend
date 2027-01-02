"""Сборка расписания с доступом к проекции имён учеников."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from functools import partial
from uuid import UUID

from sqlalchemy import Subquery
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions
from app.modules.finance import clear_payment

from .application import LessonService, OperationRejectedError
from .infrastructure import SqlLessons


def create_schedule(
    sessions: async_sessionmaker[AsyncSession],
    students: Subquery,
    connections: Subquery,
    payments: Subquery,
    secret: str,
    now: Callable[[], datetime],
    notify_lesson: Callable[
        [AsyncSession, UUID, str, datetime, tuple[int, ...] | None], Awaitable[None]
    ],
) -> LessonService:
    return LessonService(
        transactions(
            sessions,
            partial(
                SqlLessons,
                students=students,
                connections=connections,
                payments=payments,
                remove_payment=clear_payment,
                notify_lesson=notify_lesson,
                now=now,
            ),
            secret.encode(),
            lambda: OperationRejectedError("command_conflict"),
        ),
        now,
    )

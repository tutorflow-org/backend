"""Подключение учёта к доступным полям уроков и учеников."""

from collections.abc import Callable
from datetime import datetime
from functools import partial

from sqlalchemy import Subquery
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import OperationRejectedError, PaymentService
from .infrastructure import SqlPayments


def create_finance(
    sessions: async_sessionmaker[AsyncSession],
    lessons: Subquery,
    students: Subquery,
    secret: str,
    now: Callable[[], datetime],
) -> PaymentService:
    repository = partial(SqlPayments, lessons=lessons, students=students)

    return PaymentService(
        transactions(
            sessions,
            repository,
            secret.encode(),
            lambda: OperationRejectedError("command_conflict"),
        ),
        now,
    )

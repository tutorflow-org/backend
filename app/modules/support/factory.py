"""Сборка поддержки с правами, заданными владельцем установки."""

from collections.abc import Callable
from datetime import datetime
from functools import partial
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import SupportError, SupportService
from .infrastructure import Directory, SqlTickets


def create_support(
    sessions: async_sessionmaker[AsyncSession],
    directory: Directory,
    operators: frozenset[UUID],
    secret: str,
    now: Callable[[], datetime],
) -> SupportService:
    return SupportService(
        transactions(
            sessions,
            partial(SqlTickets, directory=directory),
            secret.encode(),
            lambda: SupportError("conflict"),
        ),
        operators,
        now,
    )

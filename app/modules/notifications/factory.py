"""Подключение источников событий и времени сервера."""

from collections.abc import Callable
from datetime import datetime
from functools import partial

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import NoticeUnavailableError, NotificationService
from .infrastructure import Sources, SqlInbox


def create_notifications(
    sessions: async_sessionmaker[AsyncSession],
    sources: Sources,
    secret: str,
    now: Callable[[], datetime],
) -> NotificationService:
    return NotificationService(
        transactions(
            sessions, partial(SqlInbox, sources=sources), secret.encode(), NoticeUnavailableError
        ),
        now,
    )

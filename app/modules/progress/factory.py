"""Сборка сервиса прогресса и родительских отчётов."""

from collections.abc import Callable
from datetime import datetime
from functools import partial

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import ProgressError, ProgressService
from .infrastructure import Sources, SqlReports, render


def create_progress(
    sessions: async_sessionmaker[AsyncSession],
    sources: Sources,
    secret: str,
    now: Callable[[], datetime],
) -> ProgressService:
    return ProgressService(
        transactions(
            sessions,
            partial(SqlReports, sources=sources),
            secret.encode(),
            lambda: ProgressError("conflict"),
        ),
        now,
        secret.encode(),
        render,
    )

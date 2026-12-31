"""Сборка сервисов тестов с отдельной транзакцией на команду."""

from collections.abc import Callable
from datetime import datetime
from functools import partial
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.operations import transactions

from .application import AssessmentError, AssessmentService, AttemptService, ReviewService
from .domain import learning_positions
from .infrastructure import Sources, SqlAssessments
from .infrastructure.outcomes import results


def create_assessments(
    sessions: async_sessionmaker[AsyncSession],
    sources: Sources,
    secret: str,
    now: Callable[[], datetime],
) -> AssessmentService:
    factory = transactions(
        sessions,
        partial(SqlAssessments, sources=sources),
        secret.encode(),
        lambda: AssessmentError("assessment_conflict"),
    )

    return AssessmentService(
        factory, now, AttemptService(factory, now), ReviewService(factory, now)
    )


async def outcomes(
    session: AsyncSession, attempts: list[UUID]
) -> dict[UUID, tuple[tuple[int, ...], tuple[int, ...]]]:
    return {
        item: learning_positions(maxima, answered, points)
        async for item, maxima, answered, points in results(session, attempts)
    }

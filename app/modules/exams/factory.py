"""Публичные адаптеры конструктора и банка заданий."""

from functools import partial
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .application import ExamService, trusted_card
from .application.ports import Save
from .infrastructure import find_active, select_items


async def external_card(session: AsyncSession, external_id: UUID) -> dict[str, object] | None:
    row = await find_active(session, external_id)

    return trusted_card(row) if row else None


def create_exams(sessions: async_sessionmaker[AsyncSession], save: Save) -> ExamService:
    return ExamService(partial(select_items, sessions), save)

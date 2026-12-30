"""Завершение обмена и сохранение только собственных вложений второй стороны."""

from datetime import datetime
from uuid import UUID, uuid7

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import HomeworkEventRow, HomeworkRow


async def submitted_files(session: AsyncSession, connection: UUID) -> set[UUID]:
    rows = await session.scalars(
        select(HomeworkEventRow.files)
        .join(HomeworkRow, HomeworkEventRow.homework_id == HomeworkRow.id)
        .where(HomeworkRow.connection_id == connection, HomeworkEventRow.kind == "submitted")
    )

    return {UUID(item) for files in rows for item in files}


async def close_student(session: AsyncSession, owner: UUID, now: datetime) -> None:
    events = HomeworkEventRow
    affected = select(events.homework_id).where(
        events.actor_id == owner, events.kind == "submitted"
    )

    await session.execute(
        update(HomeworkRow)
        .where(HomeworkRow.id.in_(affected), HomeworkRow.status.in_(("submitted", "revision")))
        .values(status="cancelled", changed_at=now, version=uuid7())
    )
    await session.execute(
        update(events)
        .where(events.actor_id == owner, events.kind == "submitted")
        .values(answer=None, files=[])
    )

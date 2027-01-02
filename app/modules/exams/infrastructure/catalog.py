"""Выбор только проверенных и доступных для выдачи оригиналов."""

import hashlib
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..application.ports import Item
from .models import SourceRow


def item(row: SourceRow) -> Item:
    content, passage = row.content, row.passage

    if passage and len(passage) == 64:
        common, separator, question = content.partition("\n\n")

        if separator and hashlib.sha256(common.encode()).hexdigest() == passage:
            content, passage = question, common

    return Item(
        row.id,
        row.code,
        row.revision,
        row.position,
        content,
        passage,
        row.source,
        row.checked_on,
        row.template,
        row.presentation,
        tuple(row.answer_keys),
    )


async def select_items(
    sessions: async_sessionmaker[AsyncSession],
    template: str,
    position: int | None,
    ids: list[UUID] | None,
    offset: int,
    limit: int,
) -> list[Item]:
    query = select(SourceRow).where(SourceRow.active.is_(True), SourceRow.template == template)

    if position is not None:
        query = query.where(SourceRow.position == position)

    if ids is not None:
        query = query.where(SourceRow.id.in_(ids))

    async with sessions() as session:
        rows = await session.scalars(
            query.order_by(SourceRow.position, SourceRow.id).offset(offset).limit(limit)
        )

        return [item(r) for r in rows]


async def find_active(session: AsyncSession, external_id: UUID) -> Item | None:
    row = await session.scalar(
        select(SourceRow)
        .where(SourceRow.id == external_id, SourceRow.active.is_(True))
        .with_for_update(read=True)
    )

    return item(row) if row else None

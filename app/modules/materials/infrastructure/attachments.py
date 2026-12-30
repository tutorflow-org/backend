"""Доступ к вложениям работ в транзакции назначения или сдачи."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import MaterialRow
from .objects import read_bytes


async def reserve_files(
    session: AsyncSession, owner: UUID, items: tuple[UUID, ...], now: datetime
) -> bool:
    if not items:
        return True

    rows = (
        await session.scalars(
            select(MaterialRow)
            .where(
                MaterialRow.id.in_(items),
                MaterialRow.tutor_id == owner,
                MaterialRow.deleted_at.is_(None),
                or_(MaterialRow.expires_at.is_(None), MaterialRow.expires_at > now),
            )
            .order_by(MaterialRow.id)
            .with_for_update()
        )
    ).all()

    if len(rows) != len(set(items)):
        return False

    for row in rows:
        row.expires_at = None

    return True


async def read_file(
    session: AsyncSession, owner: UUID, item: UUID
) -> tuple[str, str, bytes] | None:
    row = (
        await session.execute(
            select(MaterialRow.filename, MaterialRow.kind, MaterialRow.data).where(
                MaterialRow.id == item,
                MaterialRow.tutor_id == owner,
                MaterialRow.deleted_at.is_(None),
                MaterialRow.expires_at.is_(None),
            )
        )
    ).one_or_none()

    if row is None:
        return None

    return row.filename, row.kind, await read_bytes(session, item, row.data)


async def storage_usage(session: AsyncSession, owner: UUID) -> int:
    return (
        await session.scalar(
            select(func.sum(MaterialRow.size)).where(
                MaterialRow.tutor_id == owner, MaterialRow.deleted_at.is_(None)
            )
        )
        or 0
    )

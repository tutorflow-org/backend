"""Идентификаторы собственных вложений после прекращения связи."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AttemptRow, IssueRow


async def submitted_files(session: AsyncSession, connection: UUID) -> set[UUID]:
    rows = await session.scalars(
        select(AttemptRow.answers)
        .join(IssueRow, IssueRow.id == AttemptRow.issue_id)
        .where(IssueRow.connection_id == connection, AttemptRow.submitted_at.is_not(None))
    )

    return {
        UUID(item)
        for answers in rows
        for answer in answers.values()
        for item in answer.get("files", [])
    }

"""Поток фактов о проверенных попытках без передачи текста ответа и ключей."""

from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AttemptRow, IssueRow, VersionRow


async def results(
    session: AsyncSession, attempts: list[UUID]
) -> AsyncIterator[tuple[UUID, tuple[tuple[int, float], ...], set[str], dict[str, float | None]]]:
    if not attempts:
        return

    versions = (
        select(IssueRow.version_id)
        .join(AttemptRow, AttemptRow.issue_id == IssueRow.id)
        .where(AttemptRow.id.in_(attempts))
    )
    maxima: dict[UUID, tuple[tuple[int, float], ...]] = {}
    cards = await session.stream(
        select(VersionRow.id, VersionRow.exam_revision, VersionRow.cards)
        .where(VersionRow.id.in_(versions))
        .execution_options(yield_per=1)
    )

    async for version in cards:
        maxima[version.id] = tuple(
            (
                int(card["origin"]["position"]) if version.exam_revision else index,
                float(card["max_points"]),
            )
            for index, card in enumerate(version.cards, 1)
        )

    rows = await session.stream(
        select(AttemptRow.id, AttemptRow.answers, AttemptRow.grades, IssueRow.version_id)
        .join(IssueRow, IssueRow.id == AttemptRow.issue_id)
        .where(AttemptRow.id.in_(attempts), AttemptRow.graded_at.is_not(None))
        .execution_options(yield_per=5)
    )

    async for row in rows:
        yield (
            row.id,
            maxima[row.version_id],
            set(row.answers),
            {pos: grade.get("points") for pos, grade in row.grades.items()},
        )

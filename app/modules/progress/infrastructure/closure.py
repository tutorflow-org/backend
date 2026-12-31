"""Сохранение дат и оценок второй стороны без копирования профиля и ответов."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from uuid import UUID, uuid7

from sqlalchemy import literal, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from .models import HistoryRow, ReportRow
from .report_repository import Sources


closed_links = select(
    HistoryRow.id,
    HistoryRow.owner,
    HistoryRow.closed_at,
    literal("connection_closed").label("kind"),
).subquery("closed_links")


async def close_links(session: AsyncSession, sources: Sources, connection: UUID) -> None:
    c = sources.connections.c

    await session.execute(
        update(ReportRow)
        .where(ReportRow.student_id.in_(select(c.student_id).where(c.id == connection)))
        .values(generation=None, expires_at=None)
    )


async def preserve_history(
    session: AsyncSession,
    sources: Sources,
    owner: UUID,
    now: datetime,
    attachments: tuple[Callable[[AsyncSession, UUID], Awaitable[set[UUID]]], ...],
) -> None:
    c, lesson, w, i, a = (
        table.c
        for table in (
            sources.connections,
            sources.lessons,
            sources.homework,
            sources.issues,
            sources.attempts,
        )
    )
    links = await session.execute(
        select(sources.connections)
        .where(or_(c.account_id == owner, c.tutor_id == owner))
        .order_by(c.id)
        .with_for_update()
    )

    for link in links:
        teacher_left = owner == link.tutor_id
        survivor = link.account_id if teacher_left else link.tutor_id

        await close_links(session, sources, link.id)

        dates = await session.scalars(
            select(lesson.starts_at)
            .where(
                lesson.student_id == link.student_id,
                lesson.ends_at > link.connected_at,
                lesson.ends_at <= now,
                lesson.student_excluded_at.is_(None),
                lesson.hidden_at.is_(None),
                lesson.status == "completed",
            )
            .order_by(lesson.starts_at)
        )
        results: list[dict[str, str | None]] = []

        for row in await session.execute(
            select(w.submitted_at, w.grade, w.grading, w.maximum)
            .where(w.connection_id == link.id, w.submitted_at.is_not(None))
            .order_by(w.submitted_at)
        ):
            results.append(
                {
                    "submitted_at": utc(row.submitted_at).isoformat(),
                    "grade": str(row.grade) if row.grade is not None else None,
                    "grading": row.grading,
                    "maximum": str(row.maximum) if row.maximum is not None else None,
                }
            )

        for row in await session.execute(
            select(a.submitted_at, a.score, a.max_points, a.graded_at)
            .join(sources.issues, a.issue_id == i.id)
            .where(i.connection_id == link.id, a.submitted_at.is_not(None))
            .order_by(a.submitted_at)
        ):
            results.append(
                {
                    "submitted_at": utc(row.submitted_at).isoformat(),
                    "grade": str(row.score) if row.graded_at and row.score is not None else None,
                    "grading": "points",
                    "maximum": str(row.max_points),
                }
            )

        files: set[UUID] = set()

        if teacher_left:
            for read in attachments:
                files.update(await read(session, link.id))

        session.add(
            HistoryRow(
                id=uuid7(),
                owner=survivor,
                student_id=None if teacher_left else link.student_id,
                closed_at=now,
                lessons=[utc(value).isoformat() for value in dates],
                results=results,
                files=sorted(map(str, files)),
            )
        )

    await session.flush()

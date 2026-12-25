"""Чтение расписания одной проверенной связи в транзакции кабинета ученика."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from .application.ports import StudentLesson
from .application.student_projection import project_lessons
from .infrastructure.student_lessons import StudentSchedule


def _chronological(row: StudentLesson) -> tuple[datetime, UUID]:
    return row.starts_at, row.id


def _through(instant: datetime) -> date:
    day = instant.astimezone(UTC).date()

    return day + timedelta(days=1) if day < date.max else day


async def student_lessons(
    session: AsyncSession,
    tutor_id: UUID,
    student_id: UUID,
    connected_at: datetime,
    start: datetime,
    end: datetime,
    now: datetime,
    archived_at: datetime | None = None,
) -> list[StudentLesson]:
    if start >= end or connected_at > now or (archived_at is not None and start >= archived_at):
        return []

    calendar = StudentSchedule(session, tutor_id, student_id, connected_at)
    lessons = await calendar.list_lessons(start, end, archived_at)

    if archived_at is None:
        templates = await calendar.open_series(_through(end))

        if templates:
            lessons.extend(
                await asyncio.to_thread(project_lessons, templates, max(connected_at, start), end)
            )

    return sorted(lessons, key=_chronological)


async def next_student_lesson(
    session: AsyncSession, tutor_id: UUID, student_id: UUID, connected_at: datetime, now: datetime
) -> StudentLesson | None:
    if connected_at > now:
        return None

    calendar = StudentSchedule(session, tutor_id, student_id, connected_at)
    current = await calendar.find_next(now)
    through = _through(current.starts_at) if current else date.max
    templates = await calendar.open_series(through)

    if not templates:
        return current

    candidates = await asyncio.to_thread(project_lessons, templates, now, None)

    if current:
        candidates.append(current)

    return min(candidates, key=_chronological, default=None)

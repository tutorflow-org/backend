"""Проекция скрытых и активных повторов в транзакции возврата ученика."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from .application.ports import Slot
from .application.recurrence import expand, future_pairs
from .domain import WINDOW, series_zone
from .infrastructure.lesson_repository import apply_series, lesson_row, series_record
from .infrastructure.models import LessonRow, SeriesRow


async def expand_hidden(session: AsyncSession, template: SeriesRow, now: datetime) -> None:
    if template.until is not None:
        return

    zone = await asyncio.to_thread(series_zone, template.timezone)
    today = now.astimezone(zone).date()
    series = series_record(template)

    if template.hidden_at is not None:
        series = replace(
            series, generated_until=max(series.generated_until, today - timedelta(days=1))
        )

    updated, lessons = expand(series, today + WINDOW, zone)

    apply_series(template, updated)

    for lesson in lessons:
        row = lesson_row(template.tutor_id, lesson)
        row.hidden_at = template.hidden_at

        session.add(row)

    await session.flush()


async def expand_active(session: AsyncSession, tutor_id: UUID, now: datetime) -> None:
    query = select(SeriesRow).where(
        SeriesRow.tutor_id == tutor_id,
        SeriesRow.hidden_at.is_(None),
        SeriesRow.until.is_(None),
        SeriesRow.generated_until < now.date() + WINDOW + timedelta(days=1),
    )

    for template in await session.scalars(query):
        await expand_hidden(session, template, now)


async def distant_overlaps(
    session: AsyncSession, tutor_id: UUID, student_id: UUID, archived_at: datetime, now: datetime
) -> list[tuple[datetime, datetime]]:
    templates = (
        await session.scalars(
            select(SeriesRow).where(
                SeriesRow.tutor_id == tutor_id,
                SeriesRow.until.is_(None),
                SeriesRow.hidden_at.is_(None)
                | ((SeriesRow.hidden_at == archived_at) & (SeriesRow.student_id == student_id)),
            )
        )
    ).all()

    if not templates:
        return []

    horizon = now + WINDOW - timedelta(days=2)
    query = select(LessonRow.id, LessonRow.starts_at, LessonRow.ends_at, LessonRow.hidden_at).where(
        LessonRow.tutor_id == tutor_id,
        LessonRow.ends_at > horizon,
        (LessonRow.hidden_at.is_(None) & (LessonRow.status != "cancelled"))
        | (
            (LessonRow.hidden_at == archived_at)
            & (LessonRow.student_id == student_id)
            & (LessonRow.status == "planned")
        ),
    )
    active: list[Slot] = []
    returning: list[Slot] = []

    for row in await session.execute(query):
        rows = active if row.hidden_at is None else returning

        rows.append(Slot(row.id, utc(row.starts_at), utc(row.ends_at)))

    conflicts: list[tuple[datetime, datetime]] = []

    for item in templates:
        restoring = item.hidden_at is not None
        candidates = active if restoring else returning

        if not candidates:
            continue

        zone = await asyncio.to_thread(series_zone, item.timezone)
        matches = future_pairs(series_record(item), zone, candidates)

        for existing, proposed in matches:
            busy = existing if restoring else proposed

            conflicts.append((busy.starts_at, busy.ends_at))

    return conflicts

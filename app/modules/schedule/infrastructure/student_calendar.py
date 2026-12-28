"""Доступ к расписанию для проверки и заморозки одной карточки в общей транзакции."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Subquery, and_, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.database import utc

from .models import LessonRow, SeriesRow


@dataclass(frozen=True, slots=True)
class CalendarImpact:
    has_history: bool
    upcoming: list[tuple[datetime, datetime]]
    weekdays: list[int]
    payments: list[int]
    conflicts: list[tuple[datetime, datetime]]
    revision: str


@dataclass(frozen=True, slots=True)
class StudentCalendar:
    session: AsyncSession
    tutor_id: UUID
    payments: Subquery
    expand_active: Callable[[AsyncSession, UUID, datetime], Awaitable[None]]
    expand_hidden: Callable[[AsyncSession, SeriesRow, datetime], Awaitable[None]]

    distant_overlaps: Callable[
        [AsyncSession, UUID, UUID, datetime, datetime], Awaitable[list[tuple[datetime, datetime]]]
    ]

    def _lessons(self, student_id: UUID, archived_at: datetime | None, now: datetime):
        return and_(
            LessonRow.tutor_id == self.tutor_id,
            LessonRow.student_id == student_id,
            LessonRow.hidden_at == archived_at,
            LessonRow.status == "planned",
            LessonRow.ends_at > now,
        )

    def _series(self, student_id: UUID, archived_at: datetime | None):
        return and_(
            SeriesRow.tutor_id == self.tutor_id,
            SeriesRow.student_id == student_id,
            SeriesRow.hidden_at == archived_at,
        )

    async def inspect(
        self, student_id: UUID, archived_at: datetime | None, now: datetime
    ) -> CalendarImpact:
        await self.expand_active(self.session, self.tutor_id, now)

        templates = (
            await self.session.scalars(
                select(SeriesRow)
                .where(self._series(student_id, archived_at))
                .order_by(SeriesRow.id)
            )
        ).all()

        if archived_at is not None:
            for series in templates:
                await self.expand_hidden(self.session, series, now)

        payments = self.payments.c
        predicate = self._lessons(student_id, archived_at, now)
        rows = (
            await self.session.execute(
                select(
                    LessonRow.id,
                    LessonRow.starts_at,
                    LessonRow.ends_at,
                    LessonRow.price,
                    LessonRow.series_id,
                    payments.version,
                )
                .outerjoin(
                    self.payments,
                    and_(payments.tutor_id == self.tutor_id, payments.lesson_id == LessonRow.id),
                )
                .where(predicate)
                .order_by(LessonRow.starts_at, LessonRow.id)
            )
        ).all()
        occupied: list[tuple[datetime, datetime]] = []

        if archived_at is not None and rows:
            other = aliased(LessonRow)
            overlaps = (
                select(other.starts_at, other.ends_at)
                .select_from(LessonRow)
                .join(
                    other,
                    and_(
                        other.tutor_id == self.tutor_id,
                        other.hidden_at.is_(None),
                        other.status != "cancelled",
                        other.starts_at < LessonRow.ends_at,
                        other.ends_at > LessonRow.starts_at,
                    ),
                )
                .where(predicate)
                .distinct()
                .order_by(other.starts_at, other.ends_at)
            )
            intervals = {(utc(a), utc(b)) for a, b in await self.session.execute(overlaps)}

            intervals.update(
                await self.distant_overlaps(
                    self.session, self.tutor_id, student_id, archived_at, now
                )
            )

            occupied = sorted(intervals)

        history = bool(
            rows
            or templates
            or await self.session.scalar(
                select(
                    exists().where(
                        LessonRow.student_id == student_id, LessonRow.tutor_id == self.tutor_id
                    )
                )
            )
        )
        series_ids = {row.series_id for row in rows}
        weekdays = {
            day
            for item in templates
            if item.id in series_ids or item.until is None
            for day in item.days
        }

        return CalendarImpact(
            history,
            [(utc(row.starts_at), utc(row.ends_at)) for row in rows],
            sorted(weekdays),
            [row.price for row in rows if row.version is not None],
            occupied,
            repr([(row.id, row.price, row.version, utc(row.starts_at) <= now) for row in rows]),
        )

    async def change_visibility(
        self, student_id: UUID, archived_at: datetime | None, now: datetime
    ) -> None:
        hidden_at = now if archived_at is None else None

        await self.session.execute(
            update(LessonRow)
            .where(self._lessons(student_id, archived_at, now))
            .values(hidden_at=hidden_at, remind_from=now)
        )
        await self.session.execute(
            update(SeriesRow)
            .where(self._series(student_id, archived_at))
            .values(hidden_at=hidden_at)
        )

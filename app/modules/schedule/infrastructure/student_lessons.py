"""Выборка открытых уроков без личной информации репетитора и условий оплаты."""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import case, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ..application.ports import StudentLesson, StudentSeries
from .models import LessonRow, SeriesRow


async def connect_calendar(
    session: AsyncSession, tutor_id: UUID, student_id: UUID, connected_at: datetime
) -> None:
    unavailable = (
        (LessonRow.ends_at <= connected_at)
        | (LessonRow.status != "planned")
        | LessonRow.hidden_at.is_not(None)
    )

    await session.execute(
        update(LessonRow)
        .where(
            LessonRow.tutor_id == tutor_id,
            LessonRow.student_id == student_id,
            unavailable | LessonRow.student_excluded_at.is_not(None),
        )
        .values(student_excluded_at=case((unavailable, connected_at), else_=None))
        .execution_options(synchronize_session=False)
    )


@dataclass(frozen=True, slots=True)
class StudentSchedule:
    session: AsyncSession
    tutor_id: UUID
    student_id: UUID
    connected_at: datetime

    def _visible(self, start: datetime):
        return (
            select(
                LessonRow.id,
                LessonRow.starts_at,
                LessonRow.ends_at,
                LessonRow.status,
                LessonRow.topic,
            )
            .where(
                LessonRow.tutor_id == self.tutor_id,
                LessonRow.student_id == self.student_id,
                LessonRow.hidden_at.is_(None),
                LessonRow.student_excluded_at.is_(None),
                LessonRow.ends_at > max(start, self.connected_at),
            )
            .order_by(LessonRow.starts_at, LessonRow.id)
        )

    async def list_lessons(
        self, start: datetime, end: datetime, archived_at: datetime | None
    ) -> list[StudentLesson]:
        query = self._visible(start).where(LessonRow.starts_at < end)

        if archived_at is not None:
            query = query.where(LessonRow.ends_at <= archived_at)

        return [
            StudentLesson(row.id, utc(row.starts_at), utc(row.ends_at), row.status, topic=row.topic)
            for row in await self.session.execute(query)
        ]

    async def find_next(self, now: datetime) -> StudentLesson | None:
        query = self._visible(now).where(LessonRow.status == "planned").limit(1)
        row = (await self.session.execute(query)).one_or_none()

        return (
            StudentLesson(row.id, utc(row.starts_at), utc(row.ends_at), row.status, topic=row.topic)
            if row
            else None
        )

    async def open_series(self, through: date) -> list[StudentSeries]:
        query = select(
            SeriesRow.id,
            SeriesRow.timezone,
            SeriesRow.starts_at,
            SeriesRow.days,
            SeriesRow.generated_until,
            SeriesRow.duration,
            SeriesRow.next_index,
            SeriesRow.excluded,
            SeriesRow.topic,
        ).where(
            SeriesRow.tutor_id == self.tutor_id,
            SeriesRow.student_id == self.student_id,
            SeriesRow.hidden_at.is_(None),
            SeriesRow.until.is_(None),
            SeriesRow.generated_until < through,
        )

        return [
            StudentSeries(
                row.id,
                row.timezone,
                row.starts_at,
                tuple(row.days),
                row.generated_until,
                row.duration,
                row.next_index,
                frozenset(date.fromisoformat(value) for value in row.excluded),
                topic=row.topic,
            )
            for row in await self.session.execute(query)
        ]

"""Запросы интервалов, карточек и списка занятий в пределах владельца."""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Subquery, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ..application.ports import LessonRecord, Slot
from .models import LessonRow


@dataclass(frozen=True, slots=True)
class SqlLessons:
    session: AsyncSession
    tutor_id: UUID
    students: Subquery
    payments: Subquery

    async def find_student_name(self, student_id: UUID) -> str | None:
        student = self.students.c

        return await self.session.scalar(
            select(student.name).where(student.tutor_id == self.tutor_id, student.id == student_id)
        )

    async def candidates(self, start: datetime, end: datetime) -> list[Slot]:
        query = (
            select(LessonRow.id, LessonRow.starts_at, LessonRow.ends_at)
            .where(
                LessonRow.tutor_id == self.tutor_id,
                LessonRow.status != "cancelled",
                LessonRow.starts_at < end,
                LessonRow.ends_at > start,
            )
            .order_by(LessonRow.starts_at, LessonRow.id)
        )

        return [
            Slot(row.id, utc(row.starts_at), utc(row.ends_at))
            for row in await self.session.execute(query)
        ]

    def _query(self):
        names = self.students.c

        return (
            select(LessonRow, names.name, self.payments.c.paid_on, self.payments.c.version)
            .outerjoin(
                self.payments,
                (self.payments.c.lesson_id == LessonRow.id)
                & (self.payments.c.tutor_id == LessonRow.tutor_id),
            )
            .join(
                self.students,
                (names.id == LessonRow.student_id) & (names.tutor_id == LessonRow.tutor_id),
            )
            .where(LessonRow.tutor_id == self.tutor_id)
        )

    @staticmethod
    def _record(
        row: LessonRow, name: str, paid_on: date | None, version: UUID | None
    ) -> LessonRecord:
        return LessonRecord(
            row.id,
            utc(row.starts_at),
            utc(row.ends_at),
            row.student_id,
            name,
            row.price,
            row.status,
            paid_on,
            version,
            row.series_id,
            row.series_index,
            row.series_timezone,
        )

    async def find(self, lesson_id: UUID) -> LessonRecord | None:
        result = (
            await self.session.execute(self._query().where(LessonRow.id == lesson_id))
        ).one_or_none()

        return self._record(*result) if result else None

    def add(self, lesson: LessonRecord) -> None:
        self.session.add(
            LessonRow(
                id=lesson.id,
                tutor_id=self.tutor_id,
                student_id=lesson.student_id,
                starts_at=lesson.starts_at,
                ends_at=lesson.ends_at,
                price=lesson.price,
                status=lesson.status,
                series_id=lesson.series_id,
                series_index=lesson.series_index,
                series_timezone=lesson.series_timezone,
            )
        )

    async def following(self, series_id: UUID, index: int) -> list[LessonRecord]:
        query = (
            self._query()
            .where(
                LessonRow.series_id == series_id,
                LessonRow.series_index > index,
            )
            .order_by(LessonRow.series_index)
        )

        return [self._record(*row) for row in await self.session.execute(query)]

    async def update_lessons(self, lessons: list[LessonRecord]) -> None:
        await self.session.execute(
            update(LessonRow)
            .where(LessonRow.tutor_id == self.tutor_id)
            .execution_options(synchronize_session=False),
            [
                {
                    "id": lesson.id,
                    "starts_at": lesson.starts_at,
                    "ends_at": lesson.ends_at,
                    "price": lesson.price,
                }
                for lesson in lessons
            ],
        )

    async def set_status(self, lesson_id: UUID, status: str) -> None:
        await self.session.execute(
            update(LessonRow)
            .where(LessonRow.id == lesson_id, LessonRow.tutor_id == self.tutor_id)
            .values(status=status)
        )

    async def list_lessons(
        self,
        start: datetime | None,
        end: datetime | None,
        student_id: UUID | None,
        offset: int,
        limit: int,
    ) -> list[LessonRecord]:
        query = self._query()

        if start is not None:
            query = query.where(LessonRow.ends_at > utc(start))

        if end is not None:
            query = query.where(LessonRow.starts_at < utc(end))

        if student_id is not None:
            query = query.where(LessonRow.student_id == student_id)

        query = query.order_by(LessonRow.starts_at, LessonRow.id).offset(offset).limit(limit)

        return [self._record(*row) for row in await self.session.execute(query)]

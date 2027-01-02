"""Запросы интервалов, повторов и карточек в пределах владельца."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Subquery, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ..application.ports import LessonRecord, Series, Slot
from .models import LessonRow, SeriesRow


def series_record(row: SeriesRow) -> Series:
    return Series(
        row.id,
        row.student_id,
        row.timezone,
        row.starts_on,
        row.starts_at,
        tuple(row.days),
        row.until,
        row.generated_until,
        row.duration,
        row.price,
        row.next_index,
        frozenset(date.fromisoformat(value) for value in row.excluded),
    )


def apply_series(row: SeriesRow, series: Series) -> None:
    row.student_id = series.student_id
    row.timezone = series.timezone
    row.starts_on = series.starts_on
    row.starts_at = series.starts_at
    row.days = list(series.days)
    row.until = series.until
    row.generated_until = series.generated_until
    row.next_index = series.next_index
    row.excluded = sorted(day.isoformat() for day in series.excluded)
    row.duration = series.duration
    row.price = series.price


def lesson_row(tutor_id: UUID, lesson: LessonRecord) -> LessonRow:
    return LessonRow(
        id=lesson.id,
        tutor_id=tutor_id,
        student_id=lesson.student_id,
        starts_at=lesson.starts_at,
        ends_at=lesson.ends_at,
        price=lesson.price,
        status=lesson.status,
        series_id=lesson.series_id,
        series_index=lesson.series_index,
        series_timezone=lesson.series.timezone if lesson.series else None,
        series_date=lesson.series_date,
        is_exception=lesson.is_exception,
        revision=lesson.revision,
    )


@dataclass(frozen=True, slots=True)
class SqlLessons:
    session: AsyncSession
    tutor_id: UUID
    students: Subquery
    connections: Subquery
    payments: Subquery
    remove_payment: Callable[[AsyncSession, UUID, UUID], Awaitable[None]]

    notify_lesson: Callable[
        [AsyncSession, UUID, str, datetime, tuple[int, ...] | None], Awaitable[None]
    ]
    now: Callable[[], datetime]

    async def notify(self, lesson: LessonRecord, kind: str) -> None:
        await self.notify_lesson(
            self.session,
            lesson.id,
            kind,
            self.now(),
            lesson.series.days if lesson.series and kind in ("series", "rescheduled") else None,
        )

    async def find_student_name(self, student_id: UUID) -> str | None:
        student = self.students.c

        return await self.session.scalar(
            select(student.name).where(
                student.tutor_id == self.tutor_id,
                student.id == student_id,
                student.archived_at.is_(None),
            )
        )

    async def candidates(self, start: datetime, end: datetime) -> list[Slot]:
        names = self.students.c
        query = (
            select(
                LessonRow.id,
                LessonRow.starts_at,
                LessonRow.ends_at,
                LessonRow.series_id,
                names.name,
            )
            .join(
                self.students,
                (names.id == LessonRow.student_id) & (names.tutor_id == LessonRow.tutor_id),
            )
            .where(
                LessonRow.tutor_id == self.tutor_id,
                LessonRow.status != "cancelled",
                LessonRow.hidden_at.is_(None),
                LessonRow.starts_at < end,
                LessonRow.ends_at > start,
            )
            .order_by(LessonRow.starts_at, LessonRow.id)
        )

        return [
            Slot(
                row.id,
                utc(row.starts_at),
                utc(row.ends_at),
                series_id=row.series_id,
                conflict_student=row.name,
            )
            for row in await self.session.execute(query)
        ]

    def _query(self):
        names = self.students.c
        links = self.connections.c

        return (
            select(
                LessonRow,
                names.name,
                self.payments.c.paid_on,
                self.payments.c.version,
                SeriesRow,
                names.archived_at,
                links.id,
            )
            .outerjoin(
                self.payments,
                (self.payments.c.lesson_id == LessonRow.id)
                & (self.payments.c.tutor_id == LessonRow.tutor_id),
            )
            .outerjoin(
                SeriesRow,
                (SeriesRow.id == LessonRow.series_id) & (SeriesRow.tutor_id == LessonRow.tutor_id),
            )
            .join(
                self.students,
                (names.id == LessonRow.student_id) & (names.tutor_id == LessonRow.tutor_id),
            )
            .outerjoin(
                self.connections,
                (links.student_id == LessonRow.student_id)
                & (links.tutor_id == LessonRow.tutor_id)
                & names.archived_at.is_(None)
                & LessonRow.student_excluded_at.is_(None)
                & (LessonRow.ends_at > links.connected_at),
            )
            .where(LessonRow.tutor_id == self.tutor_id, LessonRow.hidden_at.is_(None))
        )

    @staticmethod
    def _record(
        row: LessonRow,
        name: str,
        paid_on: date | None,
        version: UUID | None,
        template: SeriesRow | None,
        archived_at: datetime | None,
        assignment_connection_id: UUID | None,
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
            row.series_index,
            row.series_date,
            series_record(template) if template else None,
            row.is_exception,
            utc(archived_at) if archived_at else None,
            row.revision,
            series_id=row.series_id,
            assignment_connection_id=assignment_connection_id,
        )

    async def find(self, lesson_id: UUID) -> LessonRecord | None:
        result = (
            await self.session.execute(self._query().where(LessonRow.id == lesson_id))
        ).one_or_none()

        return self._record(*result) if result else None

    def add(self, lesson: LessonRecord) -> None:
        row = lesson_row(self.tutor_id, lesson)
        row.remind_from = self.now()

        self.session.add(row)

    async def following(self, series_id: UUID, start: date) -> list[LessonRecord]:
        query = (
            self._query()
            .where(LessonRow.series_id == series_id, LessonRow.series_date >= start)
            .order_by(LessonRow.series_date, LessonRow.series_index)
        )

        return [self._record(*row) for row in await self.session.execute(query)]

    async def open_series(self, through: date) -> list[Series]:
        query = select(SeriesRow).where(
            SeriesRow.tutor_id == self.tutor_id,
            SeriesRow.hidden_at.is_(None),
            SeriesRow.until.is_(None),
            SeriesRow.generated_until < through,
        )

        return [series_record(row) for row in await self.session.scalars(query)]

    async def save_series(self, series: Series) -> None:
        row = await self.session.scalar(
            select(SeriesRow).where(SeriesRow.id == series.id, SeriesRow.tutor_id == self.tutor_id)
        )

        if row is None:
            row = SeriesRow(id=series.id, tutor_id=self.tutor_id)

            self.session.add(row)

        apply_series(row, series)

    async def remove_empty_series(self, series_id: UUID) -> None:
        remaining = select(LessonRow.id).where(
            LessonRow.tutor_id == self.tutor_id, LessonRow.series_id == series_id
        )

        await self.session.execute(
            delete(SeriesRow).where(
                SeriesRow.tutor_id == self.tutor_id,
                SeriesRow.id == series_id,
                ~remaining.exists(),
            )
        )

    async def update_lessons(self, lessons: list[LessonRecord]) -> None:
        if not lessons:
            return

        prior = {
            r.id: (utc(r.starts_at), r.status)
            for r in await self.session.execute(
                select(LessonRow.id, LessonRow.starts_at, LessonRow.status).where(
                    LessonRow.tutor_id == self.tutor_id,
                    LessonRow.id.in_([item.id for item in lessons]),
                )
            )
        }
        changed = [r.id for r in lessons if prior.get(r.id) != (r.starts_at, r.status)]

        if changed:
            await self.session.execute(
                update(LessonRow)
                .where(LessonRow.tutor_id == self.tutor_id, LessonRow.id.in_(changed))
                .values(remind_from=self.now())
                .execution_options(synchronize_session=False)
            )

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
                    "status": lesson.status,
                    "series_date": lesson.series_date,
                    "is_exception": lesson.is_exception,
                    "revision": lesson.revision,
                }
                for lesson in lessons
            ],
        )

    async def clear_payment(self, lesson_id: UUID) -> None:
        await self.remove_payment(self.session, self.tutor_id, lesson_id)

    async def delete_lessons(self, ids: list[UUID]) -> None:
        if ids:
            await self.session.execute(
                delete(LessonRow).where(LessonRow.tutor_id == self.tutor_id, LessonRow.id.in_(ids))
            )

    async def flush(self) -> None:
        await self.session.flush()

    async def list_lessons(
        self,
        start: datetime | None,
        end: datetime | None,
        student_id: UUID | None,
        offset: int,
        limit: int,
        scope: str,
    ) -> list[LessonRecord]:
        query = self._query()

        if scope == "assignable":
            query = query.where(self.connections.c.id.is_not(None))
        elif scope == "overview":
            query = query.where(LessonRow.status != "cancelled")
        elif scope == "attention":
            query = query.where(
                ((LessonRow.status == "planned") & (LessonRow.ends_at <= self.now()))
                | (
                    (LessonRow.status == "completed")
                    & (LessonRow.price > 0)
                    & self.payments.c.paid_on.is_(None)
                )
            )

        if start is not None:
            in_range = LessonRow.ends_at > utc(start)

            if scope == "overview":
                in_range = in_range | (LessonRow.status == "planned")

            query = query.where(in_range)

        if end is not None:
            query = query.where(LessonRow.starts_at < utc(end))

        if student_id is not None:
            query = query.where(
                LessonRow.student_id == student_id,
                self.students.c.archived_at.is_(None)
                | (LessonRow.ends_at <= self.students.c.archived_at),
            )
        else:
            query = query.where(self.students.c.archived_at.is_(None))

        query = query.order_by(LessonRow.starts_at, LessonRow.id).offset(offset).limit(limit)

        return [self._record(*row) for row in await self.session.execute(query)]

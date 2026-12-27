"""Чтение цен из расписания, запись оплаты и страницы с общим итогом."""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Subquery, delete, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ..application.ports import Entry, Ledger, PaymentRecord, UnpaidLessons
from .models import PaymentRow


async def clear_payment(session: AsyncSession, tutor_id: UUID, lesson_id: UUID) -> None:
    await session.execute(
        delete(PaymentRow).where(PaymentRow.tutor_id == tutor_id, PaymentRow.lesson_id == lesson_id)
    )


@dataclass(frozen=True, slots=True)
class SqlPayments:
    session: AsyncSession
    tutor_id: UUID
    lessons: Subquery
    students: Subquery

    def _query(self):
        lesson = self.lessons.c

        return (
            select(
                lesson.id.label("lesson_id"), lesson.price, PaymentRow.paid_on, PaymentRow.version
            )
            .select_from(self.lessons)
            .outerjoin(
                PaymentRow,
                (PaymentRow.lesson_id == lesson.id) & (PaymentRow.tutor_id == lesson.tutor_id),
            )
            .where(lesson.tutor_id == self.tutor_id)
        )

    async def find(self, lesson_id: UUID) -> PaymentRecord | None:
        lesson = self.lessons.c
        names = self.students.c
        query = (
            self._query()
            .join(
                self.students, (names.id == lesson.student_id) & (names.tutor_id == lesson.tutor_id)
            )
            .where(
                lesson.id == lesson_id,
                lesson.hidden_at.is_(None),
                names.archived_at.is_(None) | (lesson.ends_at <= names.archived_at),
            )
        )
        row = (await self.session.execute(query)).one_or_none()

        return PaymentRecord(*row) if row else None

    async def save(self, record: PaymentRecord) -> None:
        row = await self.session.scalar(
            select(PaymentRow).where(
                PaymentRow.tutor_id == self.tutor_id, PaymentRow.lesson_id == record.lesson_id
            )
        )

        if record.paid_on is None:
            if row:
                await self.session.delete(row)

            return

        if record.version is None:
            raise ValueError("Для даты оплаты требуется версия отметки.")

        if row is None:
            row = PaymentRow(tutor_id=self.tutor_id, lesson_id=record.lesson_id)

            self.session.add(row)

        row.paid_on = record.paid_on
        row.version = record.version

    async def list_entries(
        self, selection: tuple[date, date] | UnpaidLessons, offset: int, limit: int
    ) -> Ledger:
        lesson = self.lessons.c
        names = self.students.c
        query = self._query().add_columns(
            lesson.student_id, lesson.starts_at, lesson.ends_at, lesson.hidden_at
        )

        if isinstance(selection, UnpaidLessons):
            query = query.where(
                lesson.status == selection.status,
                lesson.hidden_at.is_(None),
                lesson.price >= selection.minimum_price,
                PaymentRow.paid_on.is_(None),
            )
        else:
            query = query.where(
                PaymentRow.paid_on >= selection[0], PaymentRow.paid_on < selection[1]
            )

        entries = query.cte("entries")
        lines = entries.c
        totals = (
            select(
                func.coalesce(func.sum(lines.price), 0).label("total"), func.count().label("size")
            )
            .select_from(entries)
            .cte("totals")
        )
        page = (
            select(entries)
            .order_by(
                lines.starts_at if isinstance(selection, UnpaidLessons) else lines.paid_on.desc(),
                lines.lesson_id,
            )
            .offset(offset)
            .limit(limit)
            .subquery()
        )
        statement = (
            select(
                totals.c.total,
                totals.c.size,
                page.c.lesson_id,
                page.c.student_id,
                names.name,
                page.c.starts_at,
                page.c.price,
                page.c.paid_on,
                (
                    page.c.hidden_at.is_not(None)
                    | (names.archived_at.is_not(None) & (page.c.ends_at > names.archived_at))
                ).label("read_only"),
            )
            .select_from(totals)
            .outerjoin(page, true())
            .outerjoin(
                self.students, (names.id == page.c.student_id) & (names.tutor_id == self.tutor_id)
            )
            .order_by(
                page.c.starts_at if isinstance(selection, UnpaidLessons) else page.c.paid_on.desc(),
                page.c.lesson_id,
            )
        )
        rows = (await self.session.execute(statement)).all()
        items = [
            Entry(
                row.lesson_id,
                row.student_id,
                row.name,
                utc(row.starts_at),
                row.price,
                row.paid_on,
                row.read_only,
            )
            for row in rows
            if row.lesson_id is not None
        ]

        return Ledger(int(rows[0].total), rows[0].size, items)

    async def daily_receipts(self, start: date, end: date) -> list[tuple[date, int]]:
        lesson = self.lessons.c
        query = (
            select(PaymentRow.paid_on, func.sum(lesson.price))
            .select_from(self.lessons)
            .join(
                PaymentRow,
                (PaymentRow.lesson_id == lesson.id) & (PaymentRow.tutor_id == lesson.tutor_id),
            )
            .where(
                lesson.tutor_id == self.tutor_id,
                PaymentRow.paid_on >= start,
                PaymentRow.paid_on < end,
            )
            .group_by(PaymentRow.paid_on)
        )

        return [(paid, int(amount)) for paid, amount in await self.session.execute(query)]

    async def expected(
        self, start: datetime, end: datetime, now: datetime
    ) -> list[tuple[UUID, str, datetime, int, str]]:
        lesson = self.lessons.c
        s = self.students.c
        query = (
            self._query()
            .join(self.students, (s.id == lesson.student_id) & (s.tutor_id == lesson.tutor_id))
            .add_columns(s.name, lesson.starts_at, lesson.status)
            .where(
                lesson.starts_at >= start,
                lesson.starts_at < end,
                lesson.hidden_at.is_(None),
                lesson.price > 0,
                PaymentRow.paid_on.is_(None),
                (lesson.status == "completed")
                | ((lesson.status == "planned") & (lesson.ends_at > now) & s.archived_at.is_(None)),
            )
            .order_by(lesson.starts_at, lesson.id)
        )

        return [
            (r.lesson_id, r.name, utc(r.starts_at), r.price, r.status)
            for r in await self.session.execute(query)
        ]

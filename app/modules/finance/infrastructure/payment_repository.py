"""Чтение цен из расписания, запись оплаты и страницы с общим итогом."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import Subquery, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ..application.ports import Entry, Ledger, PaymentRecord, UnpaidLessons
from .models import PaymentRow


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
        query = self._query().where(self.lessons.c.id == lesson_id)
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
        query = self._query().add_columns(lesson.student_id, lesson.starts_at)

        if isinstance(selection, UnpaidLessons):
            query = query.where(
                lesson.status == selection.status,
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
                row.lesson_id, row.student_id, row.name, utc(row.starts_at), row.price, row.paid_on
            )
            for row in rows
            if row.lesson_id is not None
        ]

        return Ledger(int(rows[0].total), rows[0].size, items)

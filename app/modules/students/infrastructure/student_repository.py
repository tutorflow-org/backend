"""Чтение карточки с расшифровкой и выборка списка без личных полей."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Subquery, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ..application.ports import StudentCalendar, StudentCard, StudentSummary
from .models import ConnectionRow, StudentRow
from .private_fields import PrivateFields


@dataclass(frozen=True, slots=True)
class SqlStudents:
    session: AsyncSession
    tutor_id: UUID
    private: PrivateFields
    calendar: StudentCalendar
    work_history: tuple[Subquery, ...] = ()

    def add(self, card: StudentCard) -> None:
        self.session.add(
            StudentRow(
                id=card.id,
                tutor_id=self.tutor_id,
                name=card.name,
                duration=card.duration,
                price=card.price,
                contacts=self.private.encrypt(card.contacts, self.tutor_id, card.id, "contacts"),
                notes=self.private.encrypt(card.notes, self.tutor_id, card.id, "notes"),
            )
        )

    async def find(self, student_id: UUID) -> StudentCard | None:
        row = await self.session.scalar(
            select(StudentRow).where(
                StudentRow.id == student_id, StudentRow.tutor_id == self.tutor_id
            )
        )

        if row is None:
            return None

        return StudentCard(
            row.id,
            row.name,
            row.duration,
            row.price,
            self.private.decrypt(row.contacts, self.tutor_id, row.id, "contacts"),
            self.private.decrypt(row.notes, self.tutor_id, row.id, "notes"),
            utc(row.archived_at) if row.archived_at else None,
            utc(row.restored_at) if row.restored_at else None,
        )

    async def update(self, card: StudentCard, fields: set[str]) -> None:
        values = {key: getattr(card, key) for key in fields}

        for key in fields & {"contacts", "notes"}:
            values[key] = self.private.encrypt(values[key], self.tutor_id, card.id, key)

        await self.session.execute(
            update(StudentRow)
            .where(StudentRow.id == card.id, StudentRow.tutor_id == self.tutor_id)
            .values(**values)
        )

    async def connection_history(self, student_id: UUID) -> tuple[UUID | None, bool]:
        rows = select(ConnectionRow.id).where(
            ConnectionRow.student_id == student_id, ConnectionRow.tutor_id == self.tutor_id
        )
        current = rows.where(ConnectionRow.revoked_at.is_(None)).scalar_subquery()
        history = (
            select(StudentRow.id)
            .where(
                StudentRow.id == student_id,
                StudentRow.tutor_id == self.tutor_id,
                StudentRow.connection_count > 0,
            )
            .exists()
        )
        active_id, has_history = (await self.session.execute(select(current, history))).one()

        for records in self.work_history:
            if has_history:
                break

            has_history = bool(
                await self.session.scalar(
                    select(records.c.id)
                    .where(records.c.student_id == student_id, records.c.tutor_id == self.tutor_id)
                    .limit(1)
                )
            )

        return active_id, has_history

    async def revoke_pending(self, student_id: UUID, now: datetime) -> None:
        await self.session.execute(
            update(ConnectionRow)
            .where(
                ConnectionRow.tutor_id == self.tutor_id,
                ConnectionRow.student_id == student_id,
                ConnectionRow.revoked_at.is_(None),
                ConnectionRow.connected_at.is_(None),
            )
            .values(revoked_at=now, encrypted_token=None, token_hash=None)
        )

    async def delete(self, student_id: UUID) -> None:
        await self.session.execute(
            delete(StudentRow).where(
                StudentRow.id == student_id, StudentRow.tutor_id == self.tutor_id
            )
        )

    async def list_students(self, offset: int, limit: int, archived: bool) -> list[StudentSummary]:
        query = (
            select(StudentRow.id, StudentRow.name, StudentRow.duration, StudentRow.price)
            .where(
                StudentRow.tutor_id == self.tutor_id,
                StudentRow.archived_at.is_not(None)
                if archived
                else StudentRow.archived_at.is_(None),
            )
            .order_by(StudentRow.id.desc())
            .offset(offset)
            .limit(limit)
        )

        return [StudentSummary(*row) for row in await self.session.execute(query)]

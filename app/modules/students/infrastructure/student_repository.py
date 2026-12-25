"""Чтение карточки с расшифровкой и выборка списка без личных полей."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..application.ports import StudentCard, StudentSummary
from .models import StudentRow
from .private_fields import PrivateFields


@dataclass(frozen=True, slots=True)
class SqlStudents:
    session: AsyncSession
    tutor_id: UUID
    private: PrivateFields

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
        )

    async def list_students(self, offset: int, limit: int) -> list[StudentSummary]:
        query = (
            select(StudentRow.id, StudentRow.name, StudentRow.duration, StudentRow.price)
            .where(StudentRow.tutor_id == self.tutor_id)
            .order_by(StudentRow.id.desc())
            .offset(offset)
            .limit(limit)
        )

        return [StudentSummary(*row) for row in await self.session.execute(query)]

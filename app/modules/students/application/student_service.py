"""Создание карточки и чтение личного списка репетитора."""

from dataclasses import asdict, dataclass, field
from uuid import UUID, uuid7

from app.core import Transaction
from app.core.rules import RuleError

from ..domain import Student
from .ports import StudentCard, StudentRepository, StudentSummary


@dataclass(frozen=True, slots=True)
class CreateStudent:
    name: str
    duration: int | None = None
    price: int | None = None
    contacts: str | None = field(default=None, repr=False)
    notes: str | None = field(default=None, repr=False)


async def _get(repo: StudentRepository, student_id: UUID) -> StudentCard:
    card = await repo.find(student_id)

    if card is None:
        raise RuleError("not_found")

    return card


@dataclass(frozen=True, slots=True)
class StudentService:
    transaction: Transaction[StudentRepository]

    async def create_student(
        self, tutor_id: UUID, key: UUID, command: CreateStudent
    ) -> StudentCard:
        student = Student(
            command.name, command.duration, command.price, command.contacts, command.notes
        )

        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(key, "createStudent", asdict(command))

            if previous is not None:
                return await _get(tx.data, previous)

            card = StudentCard(
                uuid7(),
                student.name,
                student.duration,
                student.price,
                student.contacts,
                student.notes,
            )

            tx.data.add(card)
            await tx.commit(card.id)

            return card

    async def get_student(self, tutor_id: UUID, student_id: UUID) -> StudentCard:
        async with self.transaction(tutor_id) as tx:
            return await _get(tx.data, student_id)

    async def list_students(self, tutor_id: UUID, offset: int, limit: int) -> list[StudentSummary]:
        async with self.transaction(tutor_id) as tx:
            return await tx.data.list_students(offset, limit)

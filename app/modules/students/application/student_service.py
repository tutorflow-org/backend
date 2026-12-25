"""Создание карточки и чтение личного списка репетитора."""

from dataclasses import asdict, dataclass, field
from uuid import UUID, uuid7

from ..domain import InvalidStudentError, Student
from .ports import StudentCard, StudentRepository, StudentSummary, TransactionFactory


class OperationRejectedError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)

        self.reason = reason


@dataclass(frozen=True, slots=True)
class CreateStudent:
    name: str
    duration: int | None = None
    price: int | None = None
    contacts: str | None = field(default=None, repr=False)
    notes: str | None = field(default=None, repr=False)


async def _get_student(repo: StudentRepository, student_id: UUID) -> StudentCard:
    card = await repo.find(student_id)

    if card is None:
        raise OperationRejectedError("not_found")

    return card


@dataclass(frozen=True, slots=True)
class StudentService:
    transaction: TransactionFactory

    async def create_student(
        self, tutor_id: UUID, key: UUID, command: CreateStudent
    ) -> StudentCard:
        try:
            student = Student(
                command.name, command.duration, command.price, command.contacts, command.notes
            )
        except InvalidStudentError as error:
            raise OperationRejectedError(str(error)) from error

        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(key, "createStudent", asdict(command))

            if previous is not None:
                return await _get_student(tx.repository, previous)

            card = StudentCard(
                uuid7(),
                student.name,
                student.duration,
                student.price,
                student.contacts,
                student.notes,
            )

            tx.repository.add(card)
            await tx.commit(card.id)

            return card

    async def get_student(self, tutor_id: UUID, student_id: UUID) -> StudentCard:
        async with self.transaction(tutor_id) as tx:
            return await _get_student(tx.repository, student_id)

    async def list_students(self, tutor_id: UUID, offset: int, limit: int) -> list[StudentSummary]:
        async with self.transaction(tutor_id) as tx:
            return await tx.repository.list_students(offset, limit)

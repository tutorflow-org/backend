"""Атомарные изменения карточки и расписания при архивировании и возврате."""

import hmac
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from typing import TypedDict
from uuid import UUID, uuid7

from ..domain import InvalidStudentError, Student, validate_transition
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
    guardian: str | None = field(default=None, repr=False)


class StudentChanges(TypedDict, total=False):
    name: str
    duration: int | None
    price: int | None
    contacts: str | None
    notes: str | None
    guardian: str | None


async def _get_student(repo: StudentRepository, student_id: UUID) -> StudentCard:
    card = await repo.find(student_id)

    if card is None:
        raise OperationRejectedError("not_found")

    return card


@dataclass(frozen=True, slots=True)
class ChangePreview:
    token: str
    upcoming: list[tuple[datetime, datetime]]
    weekdays: list[int]
    payments: list[int]
    conflicts: list[tuple[datetime, datetime]]
    can_delete: bool


@dataclass(frozen=True, slots=True)
class StudentService:
    transaction: TransactionFactory
    now: Callable[[], datetime]
    secret: bytes = field(repr=False)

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
            payload = asdict(command)

            if command.guardian is None:
                payload.pop("guardian")

            previous = await tx.replay(key, "createStudent", payload)

            if previous is not None:
                return await _get_student(tx.repository, previous)

            card = StudentCard(
                uuid7(),
                student.name,
                student.duration,
                student.price,
                student.contacts,
                student.notes,
                guardian=command.guardian,
            )

            tx.repository.add(card)
            await tx.commit(card.id)

            return card

    async def get_student(self, tutor_id: UUID, student_id: UUID) -> StudentCard:
        async with self.transaction(tutor_id) as tx:
            return await _get_student(tx.repository, student_id)

    async def list_students(
        self, tutor_id: UUID, offset: int, limit: int, archived: bool = False
    ) -> list[StudentSummary]:
        async with self.transaction(tutor_id) as tx:
            return await tx.repository.list_students(offset, limit, archived)

    async def update_student(
        self, tutor_id: UUID, student_id: UUID, key: UUID, changes: StudentChanges
    ) -> StudentCard:
        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(key, "updateStudent", [student_id, changes])
            card = await _get_student(tx.repository, student_id)

            if previous is not None:
                return card

            if card.archived_at is not None:
                raise OperationRejectedError("student_archived")

            if not changes or changes.keys() - StudentChanges.__optional_keys__:
                raise OperationRejectedError("invalid_change")

            candidate = replace(card, **changes)

            try:
                student = Student(
                    candidate.name,
                    candidate.duration,
                    candidate.price,
                    candidate.contacts,
                    candidate.notes,
                )
            except InvalidStudentError as error:
                raise OperationRejectedError(str(error)) from error

            updated = replace(candidate, name=student.name)

            await tx.repository.update(updated, set(changes))
            await tx.commit(card.id)

            return updated

    async def _preview(
        self, repo: StudentRepository, card: StudentCard, now: datetime
    ) -> ChangePreview:
        facts = await repo.calendar.inspect(card.id, card.archived_at, now)
        current, was_connected = await repo.connection_history(card.id)
        state = (
            asdict(card),
            current,
            was_connected,
            facts.has_history,
            facts.upcoming,
            facts.weekdays,
            facts.revision,
            facts.conflicts,
        )
        token = hmac.digest(self.secret, repr(state).encode(), "sha256").hex()

        return ChangePreview(
            token,
            facts.upcoming[:3],
            facts.weekdays,
            facts.payments,
            facts.conflicts,
            not facts.has_history and not was_connected,
        )

    async def preview_student_change(self, tutor_id: UUID, student_id: UUID) -> ChangePreview:
        async with self.transaction(tutor_id) as tx:
            await tx.lock()

            card = await _get_student(tx.repository, student_id)
            preview = await self._preview(tx.repository, card, self.now())

            await tx.commit_projection()

            return preview

    async def change_student_status(
        self,
        tutor_id: UUID,
        student_id: UUID,
        key: UUID,
        action: str,
        token: str,
        with_schedule: bool,
    ) -> UUID:
        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(
                key, "changeStudentStatus", [student_id, action, token, with_schedule]
            )

            if previous is not None:
                return previous

            card = await _get_student(tx.repository, student_id)
            now = self.now()
            preview = await self._preview(tx.repository, card, now)

            try:
                validate_transition(
                    action,
                    archived=card.archived_at is not None,
                    has_history=not preview.can_delete,
                )
            except InvalidStudentError as error:
                raise OperationRejectedError(str(error)) from error

            if not hmac.compare_digest(token, preview.token):
                raise OperationRejectedError("student_changed")

            if action == "delete":
                await tx.repository.delete(student_id)
            else:
                if action == "archive":
                    await tx.repository.revoke_pending(student_id, now)

                if action == "archive" or with_schedule:
                    await tx.repository.calendar.change_visibility(
                        student_id, card.archived_at, now
                    )

                updated = replace(card, archived_at=now if action == "archive" else None)

                await tx.repository.update(updated, {"archived_at"})

            await tx.commit(student_id)

            return student_id

"""Планирование, предупреждение о пересечениях и проведение занятия."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from uuid import UUID, uuid7

from app.core import Transaction
from app.core.rules import RuleError

from ..domain import Interval, complete, requires_mark
from .ports import LessonRecord, LessonRepository, Slot


@dataclass(frozen=True, slots=True)
class CreateLesson:
    student_id: UUID
    starts_at: datetime
    duration: int
    price: int
    confirmed_overlaps: tuple[Slot, ...] = ()


class OverlapError(Exception):
    def __init__(self, slots: list[Slot]):
        super().__init__("lesson_overlap")

        self.slots = slots


@dataclass(frozen=True, slots=True)
class LessonView(LessonRecord):
    requires_mark: bool

    @classmethod
    def at(cls, row: LessonRecord, now: datetime) -> LessonView:
        return cls(
            row.id,
            row.starts_at,
            row.ends_at,
            row.student_id,
            row.student_name,
            row.price,
            row.status,
            requires_mark(row.status, row.ends_at, now),
        )


async def _get(repository: LessonRepository, lesson_id: UUID) -> LessonRecord:
    lesson = await repository.find(lesson_id)

    if lesson is None:
        raise RuleError("not_found")

    return lesson


@dataclass(frozen=True, slots=True)
class LessonService:
    transaction: Transaction[LessonRepository]
    now: Callable[[], datetime]

    async def create_lesson(self, tutor_id: UUID, key: UUID, command: CreateLesson) -> LessonView:
        slot = Interval.plan(command.starts_at, command.duration, command.price)

        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(key, "createLesson", asdict(command))

            if previous is not None:
                return LessonView.at(await _get(tx.data, previous), self.now())

            student_name = await tx.data.find_student_name(command.student_id)

            if student_name is None:
                raise RuleError("not_found")

            conflicts = await tx.data.overlaps(slot.starts_at, slot.ends_at)

            if conflicts and set(conflicts) != set(command.confirmed_overlaps):
                raise OverlapError(conflicts)

            lesson = LessonRecord(
                uuid7(),
                slot.starts_at,
                slot.ends_at,
                command.student_id,
                student_name,
                command.price,
                "planned",
            )

            tx.data.add(lesson)
            await tx.commit(lesson.id)

            return LessonView.at(lesson, self.now())

    async def get_lesson(self, tutor_id: UUID, lesson_id: UUID) -> LessonView:
        async with self.transaction(tutor_id) as tx:
            return LessonView.at(await _get(tx.data, lesson_id), self.now())

    async def list_lessons(
        self,
        tutor_id: UUID,
        start: datetime | None,
        end: datetime | None,
        student_id: UUID | None,
        offset: int,
        limit: int,
    ) -> list[LessonView]:
        if start is not None and end is not None and start >= end:
            raise RuleError("invalid_range")

        async with self.transaction(tutor_id) as tx:
            records = await tx.data.list_lessons(start, end, student_id, offset, limit)
            now = self.now()

            return [LessonView.at(record, now) for record in records]

    async def complete_lesson(self, tutor_id: UUID, lesson_id: UUID, key: UUID) -> LessonView:
        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(key, "completeLesson", lesson_id)
            row = await _get(tx.data, lesson_id)

            if previous is None:
                row = replace(row, status=complete(row.status))

                await tx.data.set_status(row.id, row.status)
                await tx.commit(row.id)

            return LessonView.at(row, self.now())

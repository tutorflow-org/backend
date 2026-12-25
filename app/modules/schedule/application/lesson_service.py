"""Атомарные операции над расписанием одного репетитора."""

import asyncio
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from uuid import UUID, uuid7

from ..domain import (
    PLANNED,
    Interval,
    InvalidLessonError,
    LessonEdit,
    can_edit,
    cancel,
    complete,
    conflict_ids,
    requires_confirmation,
    requires_mark,
    series_zone,
    shift_start,
    validate_period,
    weekly_intervals,
)
from .commands import CreateLesson, UpdateLesson
from .ports import LessonRecord, LessonRepository, Slot, TransactionFactory


class OperationRejectedError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)

        self.reason = reason


class OverlapError(Exception):
    def __init__(self, slots: list[Slot]):
        super().__init__("lesson_overlap")

        self.slots = slots


@contextmanager
def _translate_errors() -> Generator[None]:
    try:
        yield
    except InvalidLessonError as error:
        raise OperationRejectedError(str(error)) from error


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
            row.paid_on,
            row.payment_version,
            row.series_id,
            row.series_index,
            row.series_timezone,
            requires_mark(row.status, row.ends_at, now),
        )


async def _get_lesson(repository: LessonRepository, lesson_id: UUID) -> LessonRecord:
    lesson = await repository.find(lesson_id)

    if lesson is None:
        raise OperationRejectedError("not_found")

    return lesson


async def _check_overlaps(
    repository: LessonRepository, lessons: list[LessonRecord], confirmed: tuple[Slot, ...]
) -> None:
    proposed = {row.id: Interval(row.starts_at, row.ends_at) for row in lessons}
    candidates = await repository.candidates(
        min(row.starts_at for row in lessons), max(row.ends_at for row in lessons)
    )
    existing = {row.id: Interval(row.starts_at, row.ends_at) for row in candidates}
    ids = conflict_ids(proposed, existing)
    conflicts = [slot for slot in candidates if slot.id in ids and slot.id not in proposed]

    conflicts.extend(Slot(row.id, row.starts_at, row.ends_at) for row in lessons if row.id in ids)

    if requires_confirmation(conflicts, confirmed):
        raise OverlapError(sorted(conflicts, key=lambda slot: (slot.starts_at, slot.id)))


async def _plan(command: CreateLesson, student_name: str, now: datetime) -> list[LessonRecord]:
    first = Interval.plan(command.starts_at, command.duration, command.price)
    slots = [first]
    series_id = None
    timezone = None

    if command.weekly is not None:
        timezone = command.weekly.timezone
        zone = await asyncio.to_thread(series_zone, timezone)
        slots = weekly_intervals(first, command.weekly.until, zone, now)
        series_id = uuid7()

    return [
        LessonRecord(
            id=uuid7(),
            starts_at=slot.starts_at,
            ends_at=slot.ends_at,
            student_id=command.student_id,
            student_name=student_name,
            price=command.price,
            status=PLANNED,
            paid_on=None,
            payment_version=None,
            series_id=series_id,
            series_index=index if series_id else None,
            series_timezone=timezone,
        )
        for index, slot in enumerate(slots)
    ]


async def _revise(
    repository: LessonRepository, first: LessonRecord, command: UpdateLesson, now: datetime
) -> list[LessonRecord]:
    edit = LessonEdit(
        command.starts_at, command.duration, command.price, command.scope == "following"
    )
    in_series = first.series_id is not None

    edit.validate(in_series)

    if not can_edit(first.status, first.starts_at, in_series, now):
        raise OperationRejectedError("invalid_status")

    rows = [first]
    zone = None

    if edit.following:
        assert first.series_id is not None and first.series_index is not None
        assert first.series_timezone is not None

        following = await repository.following(first.series_id, first.series_index)

        rows.extend(row for row in following if can_edit(row.status, row.starts_at, True, now))

        if edit.starts_at is not None:
            zone = await asyncio.to_thread(series_zone, first.series_timezone)

    updates: list[LessonRecord] = []

    for row in rows:
        start = edit.starts_at or row.starts_at

        if zone is not None:
            start = shift_start(row.starts_at, first.starts_at, start, zone)

        price = edit.revised_price(row.price, row.paid_on is not None)
        current = Interval(row.starts_at, row.ends_at)
        slot = edit.revise(current, start, price, in_series, now)

        updates.append(replace(row, starts_at=slot.starts_at, ends_at=slot.ends_at, price=price))

    if any(
        (new.starts_at, new.ends_at) != (old.starts_at, old.ends_at)
        for old, new in zip(rows, updates, strict=True)
    ):
        await _check_overlaps(repository, updates, command.confirmed_overlaps)

    return updates


@dataclass(frozen=True, slots=True)
class LessonService:
    transaction: TransactionFactory
    now: Callable[[], datetime]

    async def create_lesson(self, tutor_id: UUID, key: UUID, command: CreateLesson) -> LessonView:
        payload = asdict(command)

        if command.weekly is None:
            payload.pop("weekly")

        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(key, "createLesson", payload)

            if previous is not None:
                return LessonView.at(await _get_lesson(tx.repository, previous), self.now())

            student_name = await tx.repository.find_student_name(command.student_id)

            if student_name is None:
                raise OperationRejectedError("not_found")

            with _translate_errors():
                lessons = await _plan(command, student_name, self.now())

            await _check_overlaps(tx.repository, lessons, command.confirmed_overlaps)

            for lesson in lessons:
                tx.repository.add(lesson)

            await tx.commit(lessons[0].id)

            return LessonView.at(lessons[0], self.now())

    async def update_lesson(
        self, tutor_id: UUID, lesson_id: UUID, key: UUID, command: UpdateLesson
    ) -> LessonView:
        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(
                key, "updateLesson", {"lesson_id": lesson_id, **asdict(command)}
            )
            first = await _get_lesson(tx.repository, lesson_id)

            if previous is not None:
                return LessonView.at(first, self.now())

            with _translate_errors():
                lessons = await _revise(tx.repository, first, command, self.now())

            await tx.repository.update_lessons(lessons)
            await tx.commit(first.id)

            return LessonView.at(lessons[0], self.now())

    async def get_lesson(self, tutor_id: UUID, lesson_id: UUID) -> LessonView:
        async with self.transaction(tutor_id) as tx:
            return LessonView.at(await _get_lesson(tx.repository, lesson_id), self.now())

    async def list_lessons(
        self,
        tutor_id: UUID,
        start: datetime | None,
        end: datetime | None,
        student_id: UUID | None,
        offset: int,
        limit: int,
    ) -> list[LessonView]:
        with _translate_errors():
            validate_period(start, end)

        async with self.transaction(tutor_id) as tx:
            records = await tx.repository.list_lessons(start, end, student_id, offset, limit)
            now = self.now()

            return [LessonView.at(record, now) for record in records]

    async def complete_lesson(self, tutor_id: UUID, lesson_id: UUID, key: UUID) -> LessonView:
        return await self._set_status(tutor_id, lesson_id, key, "completeLesson", complete)

    async def cancel_lesson(self, tutor_id: UUID, lesson_id: UUID, key: UUID) -> LessonView:
        return await self._set_status(tutor_id, lesson_id, key, "cancelLesson", cancel)

    async def _set_status(
        self,
        tutor_id: UUID,
        lesson_id: UUID,
        key: UUID,
        action: str,
        transition: Callable[[str], str],
    ) -> LessonView:
        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(key, action, lesson_id)
            row = await _get_lesson(tx.repository, lesson_id)

            if previous is None:
                with _translate_errors():
                    row = replace(row, status=transition(row.status))

                await tx.repository.set_status(row.id, row.status)
                await tx.commit(row.id)

            return LessonView.at(row, self.now())

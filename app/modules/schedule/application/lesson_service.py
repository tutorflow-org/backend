"""Атомарные операции над расписанием одного репетитора."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from uuid import UUID, uuid7

from ..domain import (
    PLANNED,
    Interval,
    InvalidLessonError,
    LessonEdit,
    cancel,
    complete,
    conflict_ids,
    requires_confirmation,
    requires_mark,
    validate_period,
)
from .commands import CreateLesson, Removal, RestoreLesson, UpdateLesson
from .ports import LessonRecord, LessonRepository, Series, Slot, TransactionFactory
from .recurrence import extend_calendar, future_conflicts, plan, visible_through
from .removal import RemovalPlan, RemovalPreview, lesson_version
from .series_changes import revise_series


class OperationRejectedError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)

        self.reason = reason


class OverlapError(Exception):
    def __init__(self, slots: list[Slot], checked_until: date | None):
        super().__init__("lesson_overlap")

        self.slots = slots
        self.checked_until = checked_until


@contextmanager
def _translate_errors() -> Generator[None]:
    try:
        yield
    except InvalidLessonError as error:
        raise OperationRejectedError(str(error)) from error
    except OverflowError as error:
        raise OperationRejectedError("invalid_start") from error


@dataclass(frozen=True, slots=True)
class LessonView(LessonRecord):
    requires_mark: bool
    version: str
    series_timezone: str | None
    series_days: tuple[int, ...] | None
    series_until: date | None
    series_start_time: str | None
    series_duration: int | None
    series_price: int | None
    student_archived: bool

    @classmethod
    def at(cls, row: LessonRecord, now: datetime) -> LessonView:
        series = row.series
        archived = row.archived_at is not None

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
            row.series_index,
            row.series_date,
            series,
            row.is_exception,
            row.archived_at,
            row.revision,
            not archived and requires_mark(row.status, row.ends_at, now),
            lesson_version(row),
            series.timezone if series else None,
            series.days if series else None,
            series.until if series else None,
            series.starts_at.isoformat(timespec="minutes") if series else None,
            series.duration if series else None,
            series.price if series else None,
            archived,
            series_id=row.series_id,
            assignment_connection_id=row.assignment_connection_id,
        )


async def _get_lesson(repository: LessonRepository, lesson_id: UUID) -> LessonRecord:
    lesson = await repository.find(lesson_id)

    if lesson is None or (lesson.archived_at and lesson.ends_at > lesson.archived_at):
        raise OperationRejectedError("not_found")

    return lesson


async def _check_overlaps(
    repository: LessonRepository,
    lessons: list[LessonRecord],
    confirmed: tuple[Slot, ...],
    *,
    removed: frozenset[UUID] = frozenset(),
    series: Series | None = None,
) -> None:
    if not lessons:
        return

    proposed = {row.id: Interval(row.starts_at, row.ends_at) for row in lessons}
    end = max(row.ends_at for row in lessons)

    await extend_calendar(
        repository, visible_through(None, end, end), series.id if series else None
    )

    candidates = await repository.candidates(min(row.starts_at for row in lessons), end)
    existing = {
        row.id: Interval(row.starts_at, row.ends_at) for row in candidates if row.id not in removed
    }
    ids = conflict_ids(proposed, existing)
    conflicts = [slot for slot in candidates if slot.id in ids and slot.id not in proposed]

    conflicts.extend(
        Slot(
            row.id,
            row.starts_at,
            row.ends_at,
            series_id=row.series_id,
            conflict_student=row.student_name,
        )
        for row in lessons
        if row.id in ids
    )

    if series is not None and series.until is None:
        conflicts.extend(await future_conflicts(repository, series, removed))

        conflicts = list(dict.fromkeys(conflicts))

    if requires_confirmation(conflicts, confirmed):
        raise OverlapError(
            sorted(conflicts, key=lambda slot: (slot.starts_at, slot.id)),
            series.generated_until if series and series.until is None else None,
        )


async def _revise(
    repository: LessonRepository, first: LessonRecord, command: UpdateLesson, now: datetime
) -> UUID:
    edit = LessonEdit(
        command.starts_at, command.duration, command.price, command.scope == "following"
    )

    edit.validate(first.series_id is not None, command.weekly is not None)

    if edit.following:
        if first.archived_at:
            raise InvalidLessonError("archived")

        assert first.series_id is not None and first.series_date is not None

        rows = await repository.following(first.series_id, first.series_date)
        changes = await revise_series(first, rows, edit, command, now)
        removed = frozenset(changes.dropped) | {
            row.id for row in changes.changed if row.status == "cancelled"
        }

        await _check_overlaps(
            repository,
            changes.check,
            command.confirmed_overlaps,
            removed=removed,
            series=changes.series,
        )
        await repository.save_series(changes.series)
        await repository.delete_lessons(changes.dropped)
        await repository.update_lessons(changes.changed)

        for lesson in changes.added:
            repository.add(lesson)

        return changes.result_id

    price = edit.revised_price(first.price, first.paid_on is not None)
    current = Interval(first.starts_at, first.ends_at)
    slot = edit.revise(current, edit.starts_at or first.starts_at, price, False, now)

    if first.archived_at and slot.ends_at > first.archived_at:
        raise InvalidLessonError("archived")

    updated = replace(
        first,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        price=price,
        is_exception=first.is_exception or (first.series_id is not None and slot != current),
    )

    if slot != current and first.status != "cancelled":
        await _check_overlaps(repository, [updated], command.confirmed_overlaps)

    if first.paid_on and price == 0:
        await repository.clear_payment(first.id)

    await repository.update_lessons([updated])

    return first.id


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
                lessons = await plan(command, student_name, self.now())

                await _check_overlaps(
                    tx.repository, lessons, command.confirmed_overlaps, series=lessons[0].series
                )

            if lessons[0].series:
                await tx.repository.save_series(lessons[0].series)

            for lesson in lessons:
                tx.repository.add(lesson)

            await tx.repository.notify(lessons[0], "series" if lessons[0].series else "scheduled")
            await tx.repository.flush()

            first = await _get_lesson(tx.repository, lessons[0].id)

            await tx.commit(lessons[0].id)

            return LessonView.at(first, self.now())

    async def update_lesson(
        self, tutor_id: UUID, lesson_id: UUID, key: UUID, command: UpdateLesson
    ) -> LessonView:
        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(
                key, "updateLesson", {"lesson_id": lesson_id, **asdict(command)}
            )

            if previous is not None:
                return LessonView.at(await _get_lesson(tx.repository, previous), self.now())

            first = await _get_lesson(tx.repository, lesson_id)

            with _translate_errors():
                result = await _revise(tx.repository, first, command, self.now())

            await tx.repository.flush()

            lesson = await _get_lesson(tx.repository, result)

            if (first.starts_at, first.ends_at) != (
                lesson.starts_at,
                lesson.ends_at,
            ) or command.weekly is not None:
                await tx.repository.notify(lesson, "rescheduled")

            await tx.commit(result)

            return LessonView.at(lesson, self.now())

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
        scope: str = "all",
    ) -> list[LessonView]:
        with _translate_errors():
            validate_period(start, end)

            through = visible_through(start, end, self.now())

        async with self.transaction(tutor_id) as tx:
            if await tx.repository.open_series(through):
                await tx.lock()

                with _translate_errors():
                    if await extend_calendar(tx.repository, through):
                        await tx.commit_projection()

            records = await tx.repository.list_lessons(start, end, student_id, offset, limit, scope)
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

            if previous is not None and action == "cancelLesson" and row.revision != key:
                raise OperationRejectedError("stale_lesson")

            if previous is None:
                with _translate_errors():
                    status = transition(row.status)

                if status == row.status and action == "cancelLesson":
                    raise OperationRejectedError("stale_lesson")

                if status != row.status:
                    row = replace(row, status=status, revision=key)

                    await tx.repository.update_lessons([row])

                    if action == "cancelLesson":
                        await tx.repository.notify(row, "cancelled")

                await tx.commit(row.id)

            return LessonView.at(row, self.now())

    async def restore_lesson(
        self, tutor_id: UUID, lesson_id: UUID, key: UUID, command: RestoreLesson
    ) -> LessonView:
        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(key, "restoreLesson", (lesson_id, asdict(command)))
            row = await _get_lesson(tx.repository, lesson_id)

            if previous is not None:
                return LessonView.at(row, self.now())

            if row.status != command.status or command.version != lesson_version(row):
                raise OperationRejectedError("stale_lesson")

            if row.status == "cancelled":
                with _translate_errors():
                    await _check_overlaps(tx.repository, [row], command.confirmed_overlaps)

            row = replace(row, status=PLANNED, revision=uuid7())

            await tx.repository.update_lessons([row])
            await tx.repository.notify(row, "restored")
            await tx.commit(row.id)

            return LessonView.at(row, self.now())

    async def preview_removal(
        self,
        tutor_id: UUID,
        lesson_id: UUID,
        command: Removal,
    ) -> RemovalPreview:
        async with self.transaction(tutor_id) as tx:
            await tx.lock()

            first = await _get_lesson(tx.repository, lesson_id)

            with _translate_errors():
                removal = await RemovalPlan.prepare(tx.repository, first, command, self.now())

                return removal.preview()

    async def remove_lesson(
        self,
        tutor_id: UUID,
        lesson_id: UUID,
        key: UUID,
        command: Removal,
        token: str,
    ) -> UUID:
        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(key, "removeLesson", (lesson_id, asdict(command), token))

            if previous is not None:
                return previous

            first = await _get_lesson(tx.repository, lesson_id)

            with _translate_errors():
                removal = await RemovalPlan.prepare(tx.repository, first, command, self.now())

                await removal.apply(tx.repository, token)

            await tx.commit(lesson_id)

            return lesson_id

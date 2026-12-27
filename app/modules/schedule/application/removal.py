"""Предварительный расчёт и применение последствий удаления и завершения повторов."""

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from hashlib import sha256

from ..domain import InvalidLessonError, can_edit
from .commands import Removal
from .ports import LessonRecord, LessonRepository
from .series_changes import discard


def lesson_version(row: LessonRecord) -> str:
    facts = (
        row.id,
        row.starts_at.isoformat(),
        row.ends_at.isoformat(),
        row.status,
        row.price,
        row.topic,
        row.paid_on,
        row.payment_version,
        row.revision,
        row.archived_at,
    )

    return sha256(str(facts).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class RemovalPreview:
    token: str
    count: int
    open_ended: bool
    paid_count: int
    paid_amount: int
    expected_amount: int
    completed_count: int
    cancelled_count: int
    starts_at: datetime
    ends_at: datetime | None
    items: list[LessonRecord]
    student_name: str
    series_date: date | None
    days: tuple[int, ...] | None


@dataclass(frozen=True, slots=True)
class RemovalPlan:
    first: LessonRecord
    command: Removal
    affected: list[LessonRecord]

    @classmethod
    async def prepare(
        cls, repository: LessonRepository, first: LessonRecord, command: Removal, now: datetime
    ) -> RemovalPlan:
        if first.archived_at:
            raise InvalidLessonError("archived")

        if command.scope == "one":
            if command.action == "finish":
                raise InvalidLessonError("invalid_scope")

            return cls(first, command, [first])

        if first.series is None or first.series_date is None:
            raise InvalidLessonError("invalid_scope")

        rows = await repository.following(first.series.id, first.series_date)

        if command.action == "finish":
            if not can_edit(first.status, first.starts_at, True, now):
                raise InvalidLessonError("invalid_status")

            rows = [row for row in rows if can_edit(row.status, row.starts_at, True, now)]

        return cls(first, command, rows)

    def preview(self) -> RemovalPreview:
        series = self.first.series
        rows = self.affected
        open_ended = (
            self.command.scope == "following" and series is not None and series.until is None
        )
        paid = [row for row in rows if row.paid_on]
        facts = (
            self.first.id,
            self.first.student_name,
            self.command,
            series.days if series else (),
            series.until if series else None,
            [(row.series_date, lesson_version(row)) for row in rows],
        )

        return RemovalPreview(
            sha256(str(facts).encode()).hexdigest(),
            len(rows),
            open_ended,
            len(paid),
            sum(row.price for row in paid),
            sum(row.price for row in rows if row.status == "completed" and not row.paid_on),
            sum(row.status == "completed" for row in rows),
            sum(row.status == "cancelled" for row in rows),
            self.first.starts_at,
            None if open_ended else rows[-1].ends_at,
            [row for row in rows if row.paid_on or row.is_exception],
            self.first.student_name,
            self.first.series_date,
            series.days if series else None,
        )

    async def apply(self, repository: LessonRepository, token: str) -> None:
        if token != self.preview().token:
            raise InvalidLessonError("stale_removal")

        if self.command.action == "finish":
            cancelled, dropped = discard(self.affected)

            await repository.update_lessons(cancelled)
        else:
            dropped = [row.id for row in self.affected]

        await repository.delete_lessons(dropped)

        series = self.first.series
        boundary = self.first.series_date

        if series and boundary:
            if self.command.scope == "following":
                end = boundary - timedelta(days=1)
                series = replace(
                    series,
                    until=min(end, series.until or end),
                    generated_until=min(end, series.generated_until),
                )
            elif self.command.action == "delete":
                series = replace(series, excluded=series.excluded | {boundary})

            await repository.save_series(series)

            if series.until is not None:
                await repository.remove_empty_series(series.id)

"""Пересчёт будущей части расписания по исходным позициям уроков."""

import asyncio
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo

from ..domain import (
    WINDOW,
    Interval,
    InvalidLessonError,
    LessonEdit,
    can_edit,
    occurrence,
    series_zone,
    validate_days,
    validate_open_hours,
    weekly_dates,
)
from .commands import UpdateLesson
from .ports import LessonRecord, Series
from .recurrence import new_occurrences


@dataclass(frozen=True, slots=True)
class SeriesChanges:
    series: Series
    changed: list[LessonRecord]
    added: list[LessonRecord]
    dropped: list[UUID]
    check: list[LessonRecord]
    result_id: UUID


def discard(rows: list[LessonRecord]) -> tuple[list[LessonRecord], list[UUID]]:
    cancelled = [replace(row, status="cancelled", revision=uuid7()) for row in rows if row.paid_on]
    dropped = [row.id for row in rows if row.paid_on is None]

    return cancelled, dropped


def _template(
    series: Series, boundary: date, command: UpdateLesson, zone: ZoneInfo
) -> tuple[Series, timedelta]:
    weekly = command.weekly
    shift = timedelta()
    clock = series.starts_at

    if weekly and weekly.timezone != series.timezone:
        raise InvalidLessonError("invalid_timezone")

    if command.starts_at is not None:
        local = command.starts_at.astimezone(zone)
        clock = local.time().replace(fold=0)
        shift = local.date() - boundary

    if weekly:
        days = validate_days(weekly.days or series.days)
        until = weekly.until
    else:
        days = tuple(sorted((day - 1 + shift.days) % 7 + 1 for day in series.days))
        until = series.until + shift if series.until else None

    if until is None and (weekly or command.starts_at is not None):
        validate_open_hours(boundary + shift, clock, zone, days)

    generated_until = until or series.generated_until + shift

    if weekly and until is None:
        generated_until = max(generated_until, boundary + shift + WINDOW)

    excluded = frozenset(day + shift if day >= boundary else day for day in series.excluded)

    return replace(
        series,
        starts_at=clock,
        days=days,
        until=until,
        generated_until=generated_until,
        topic=series.topic if command.topic is None else command.topic or None,
        price=command.price if command.price is not None else series.price,
        duration=command.duration if command.duration is not None else series.duration,
        excluded=excluded,
    ), shift


def _change(
    row: LessonRecord, day: date, series: Series, edit: LessonEdit, zone: ZoneInfo, now: datetime
) -> LessonRecord:
    price = edit.revised_price(row.price, row.paid_on is not None)
    slot = Interval(row.starts_at, row.ends_at)

    if not row.is_exception:
        start = row.starts_at

        if edit.starts_at is not None:
            start = occurrence(day, series.starts_at, zone, series.duration, price).starts_at

        slot = edit.revise(slot, start, price, True, now)

    return replace(
        row,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        series_date=day,
        topic=row.topic if edit.topic is None else series.topic,
        price=price,
        series=series,
    )


async def revise_series(
    first: LessonRecord,
    rows: list[LessonRecord],
    edit: LessonEdit,
    command: UpdateLesson,
    now: datetime,
) -> SeriesChanges:
    if first.series is None or first.series_date is None:
        raise InvalidLessonError("invalid_scope")

    if not can_edit(first.status, first.starts_at, True, now):
        raise InvalidLessonError("invalid_status")

    current = first.series
    boundary = first.series_date
    zone = await asyncio.to_thread(series_zone, current.timezone)
    series, shift = _template(current, boundary, command, zone)
    start = boundary + shift

    if start < now.astimezone(zone).date():
        raise InvalidLessonError("past_occurrence")

    original = {row.series_date + shift: row for row in rows if row.series_date}
    selected = set(original)

    if command.weekly is not None:
        selected = (
            set(
                weekly_dates(
                    start, series.generated_until, series.days, limited=series.until is not None
                )
            )
            - series.excluded
        )

    changes: list[LessonRecord] = []
    removed: list[LessonRecord] = []
    check: list[LessonRecord] = []

    for day, row in original.items():
        if not can_edit(row.status, row.starts_at, True, now):
            continue

        if day not in selected:
            removed.append(row)

            continue

        revised = _change(row, day, series, edit, zone, now)

        if (row.starts_at, row.ends_at) != (revised.starts_at, revised.ends_at):
            check.append(revised)

        changes.append(revised)

    added = new_occurrences(series, sorted(selected - original.keys()), zone, first.student_name)

    if any(row.starts_at < now for row in added):
        raise InvalidLessonError("past_occurrence")

    if not (changes or added):
        raise InvalidLessonError("invalid_series")

    result = min(changes + added, key=lambda row: row.series_date or date.max)
    cancelled, dropped = discard(removed)

    return SeriesChanges(
        replace(series, next_index=series.next_index + len(added)),
        changes + cancelled,
        added,
        dropped,
        check + added,
        result.id,
    )

"""Планирование и продолжение календаря без повторного заполнения пропусков."""

import asyncio
import logging
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID, uuid5, uuid7
from zoneinfo import ZoneInfo

from ..domain import (
    PLANNED,
    WINDOW,
    Interval,
    InvalidLessonError,
    local_time_exists,
    occurrence,
    series_zone,
    weekly_dates,
    weekly_intervals,
)
from .commands import CreateLesson
from .ports import LessonRecord, LessonRepository, Series, Slot, StudentSeries


def occurrence_id(series_id: UUID, index: int, day: date) -> UUID:
    return uuid5(series_id, f"{index}/{day}")


def planned(
    student_id: UUID,
    name: str,
    slot: Interval,
    price: int,
    series: Series | None = None,
    index: int | None = None,
    day: date | None = None,
    topic: str | None = None,
) -> LessonRecord:
    if series:
        assert index is not None and day is not None

        lesson_id = occurrence_id(series.id, index, day)
    else:
        lesson_id = uuid7()

    return LessonRecord(
        id=lesson_id,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        student_id=student_id,
        student_name=name,
        price=price,
        topic=series.topic if series else topic,
        status=PLANNED,
        paid_on=None,
        payment_version=None,
        series_id=series.id if series else None,
        series_index=index,
        series_date=day,
        series=series,
        is_exception=False,
        archived_at=None,
        revision=None,
    )


async def plan(command: CreateLesson, student_name: str, now: datetime) -> list[LessonRecord]:
    first = Interval.plan(command.starts_at, command.duration, command.price)

    if command.weekly is None:
        return [
            planned(
                command.student_id, student_name, first, command.price, topic=command.topic or None
            )
        ]

    weekly = command.weekly
    zone = await asyncio.to_thread(series_zone, weekly.timezone)
    slots = weekly_intervals(first, weekly.until, zone, now, weekly.days)
    local = first.starts_at.astimezone(zone)
    series = Series(
        uuid7(),
        command.student_id,
        weekly.timezone,
        local.date(),
        local.time().replace(fold=0),
        tuple(sorted(weekly.days)) or (local.isoweekday(),),
        weekly.until,
        weekly.until or local.date() + WINDOW,
        command.duration,
        command.price,
        len(slots),
        topic=command.topic or None,
    )

    return [
        planned(
            command.student_id,
            student_name,
            slot,
            command.price,
            series,
            index,
            slot.starts_at.astimezone(zone).date(),
        )
        for index, slot in enumerate(slots)
    ]


def new_occurrences(
    series: Series, dates: list[date], zone: ZoneInfo, name: str = ""
) -> list[LessonRecord]:
    return [
        planned(
            series.student_id,
            name,
            occurrence(day, series.starts_at, zone, series.duration, series.price),
            series.price,
            series,
            index,
            day,
        )
        for index, day in enumerate(dates, series.next_index)
    ]


def available_dates(
    series: Series | StudentSeries,
    first: date,
    through: date,
    zone: ZoneInfo,
) -> list[date]:
    days = weekly_dates(first, through, series.days, limited=False)
    days = [day for day in days if day not in series.excluded]
    valid = [day for day in days if local_time_exists(day, series.starts_at, zone)]

    if len(days) != len(valid):
        logging.getLogger(__name__).warning(
            "schedule_nonexistent_local_time count=%d", len(days) - len(valid)
        )

    return valid


def expand(series: Series, through: date, zone: ZoneInfo) -> tuple[Series, list[LessonRecord]]:
    if series.until is not None or through <= series.generated_until:
        return series, []

    valid = available_dates(series, series.generated_until + timedelta(days=1), through, zone)
    lessons = new_occurrences(series, valid, zone)

    return replace(
        series, generated_until=through, next_index=series.next_index + len(valid)
    ), lessons


async def extend_calendar(
    repository: LessonRepository, through: date, skip: UUID | None = None
) -> bool:
    pending = await repository.open_series(through)
    zones: dict[str, ZoneInfo] = {}
    changed = False

    for series in pending:
        if series.id == skip:
            continue

        if series.timezone not in zones:
            zones[series.timezone] = await asyncio.to_thread(series_zone, series.timezone)

        updated, rows = expand(series, through, zones[series.timezone])

        await repository.save_series(updated)

        for row in rows:
            repository.add(row)

        changed = True

    if changed:
        await repository.flush()

    return changed


def visible_through(start: datetime | None, end: datetime | None, now: datetime) -> date:
    try:
        if end is not None:
            return end.astimezone(UTC).date() + timedelta(days=1)

        return max(start or now, now).date() + WINDOW
    except OverflowError as error:
        raise InvalidLessonError("invalid_range") from error


async def future_conflicts(
    repository: LessonRepository,
    series: Series,
    removed: frozenset[UUID],
) -> list[Slot]:
    zone = await asyncio.to_thread(series_zone, series.timezone)
    after = datetime.combine(series.generated_until + timedelta(days=1), time.min, zone)
    candidates = await repository.candidates(
        after.astimezone(UTC), datetime.max.replace(tzinfo=UTC)
    )

    return [slot for slot, _ in future_pairs(series, zone, candidates) if slot.id not in removed]


def future_pairs(
    series: Series, zone: ZoneInfo, candidates: list[Slot]
) -> list[tuple[Slot, Interval]]:
    after = series.generated_until + timedelta(days=1)
    conflicts: list[tuple[Slot, Interval]] = []

    for slot in candidates:
        start = (slot.starts_at - timedelta(minutes=series.duration)).astimezone(zone).date()
        end = slot.ends_at.astimezone(zone).date()

        for day in weekly_dates(max(start, after), end, series.days, limited=False):
            if day in series.excluded or not local_time_exists(day, series.starts_at, zone):
                continue

            proposed = occurrence(day, series.starts_at, zone, series.duration, series.price)

            if proposed.starts_at < slot.ends_at and proposed.ends_at > slot.starts_at:
                conflicts.append((slot, proposed))

                break

    return conflicts

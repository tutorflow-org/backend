"""Дни повторов, местное время и границы расчёта расписания."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .lesson import Interval, InvalidLessonError


MAX_OCCURRENCES = 260
WINDOW = timedelta(weeks=26)


def series_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError, OSError) as error:
        raise InvalidLessonError("invalid_timezone") from error


def _local_start(local: datetime) -> datetime:
    instant = local.astimezone(UTC)

    if instant.astimezone(local.tzinfo) != local:
        raise InvalidLessonError("invalid_start")

    return instant


def local_time_exists(day: date, clock: time, zone: ZoneInfo) -> bool:
    local = datetime.combine(day, clock, zone)

    return local.astimezone(UTC).astimezone(zone) == local


def validate_open_hours(start: date, clock: time, zone: ZoneInfo, days: tuple[int, ...]) -> None:
    for day in weekly_dates(start, start + timedelta(days=370), days, limited=False):
        if not local_time_exists(day, clock, zone):
            raise InvalidLessonError("nonexistent_time")


def occurrence(day: date, clock: time, zone: ZoneInfo, duration: int, price: int) -> Interval:
    try:
        return Interval.plan(_local_start(datetime.combine(day, clock, zone)), duration, price)
    except OverflowError as error:
        raise InvalidLessonError("invalid_start") from error


def validate_days(days: tuple[int, ...]) -> tuple[int, ...]:
    if not days or len(set(days)) != len(days) or any(not 1 <= day <= 7 for day in days):
        raise InvalidLessonError("invalid_days")

    return tuple(sorted(days))


def weekly_dates(start: date, through: date, days: tuple[int, ...], *, limited: bool) -> list[date]:
    span = (through - start).days

    if span < 0:
        return []

    if span > (7 * MAX_OCCURRENCES if limited else 3660):
        raise InvalidLessonError("invalid_series" if limited else "invalid_range")

    result = sorted(
        start + timedelta(days=offset)
        for day in days
        for offset in range((day - start.isoweekday()) % 7, span + 1, 7)
    )

    if limited and len(result) > MAX_OCCURRENCES:
        raise InvalidLessonError("invalid_series")

    return result


def weekly_intervals(
    first: Interval, until: date | None, zone: ZoneInfo, now: datetime, days: tuple[int, ...] = ()
) -> list[Interval]:
    try:
        local = first.starts_at.astimezone(zone)

        if local.date() < now.astimezone(zone).date():
            raise InvalidLessonError("invalid_series")

        weekdays = validate_days(days or (local.isoweekday(),))

        if until is None:
            validate_open_hours(local.date(), local.time(), zone, weekdays)

        dates = weekly_dates(
            local.date(),
            until or local.date() + WINDOW,
            weekdays,
            limited=until is not None,
        )

        if not dates:
            raise InvalidLessonError("invalid_series")

        duration = (first.ends_at - first.starts_at) // timedelta(minutes=1)

        return [
            first
            if day == local.date()
            else occurrence(day, local.time().replace(fold=0), zone, duration, 0)
            for day in dates
        ]
    except OverflowError as error:
        raise InvalidLessonError("invalid_start") from error


def shift_start(current: datetime, anchor: datetime, target: datetime, zone: ZoneInfo) -> datetime:
    try:
        if target.astimezone(UTC) == anchor.astimezone(UTC):
            return current

        if current == anchor:
            return target

        shift = target.astimezone(zone) - anchor.astimezone(zone)

        if not shift:
            return current

        return _local_start(current.astimezone(zone) + shift)
    except OverflowError as error:
        raise InvalidLessonError("invalid_start") from error

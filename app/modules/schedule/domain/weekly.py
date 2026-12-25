"""Еженедельные повторы и переносы в местном времени исходной серии."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .lesson import Interval, InvalidLessonError


MAX_OCCURRENCES = 260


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


def weekly_intervals(first: Interval, until: date, zone: ZoneInfo, now: datetime) -> list[Interval]:
    try:
        local = first.starts_at.astimezone(zone)
        count = (until - local.date()).days // 7 + 1

        if local.date() < now.astimezone(zone).date() or not 1 <= count <= MAX_OCCURRENCES:
            raise InvalidLessonError("invalid_series")

        duration = first.ends_at - first.starts_at
        result = [first]

        for index in range(1, count):
            start = _local_start(local + timedelta(weeks=index))

            result.append(Interval(start, start + duration))

        return result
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

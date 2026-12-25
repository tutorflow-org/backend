"""Временные границы и результат индивидуального занятия."""

from collections.abc import Hashable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


PLANNED = "planned"


class InvalidLessonError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Interval:
    starts_at: datetime
    ends_at: datetime

    @classmethod
    def plan(cls, starts_at: datetime, duration: int, price: int) -> Interval:
        if starts_at.utcoffset() is None or starts_at.second or starts_at.microsecond:
            raise InvalidLessonError("invalid_start")

        if type(duration) is not int or not 1 <= duration <= 720:
            raise InvalidLessonError("invalid_duration")

        if type(price) is not int or not 0 <= price <= 999999:
            raise InvalidLessonError("invalid_price")

        try:
            start = starts_at.astimezone(UTC)

            return cls(start, start + timedelta(minutes=duration))
        except OverflowError as error:
            raise InvalidLessonError("invalid_start") from error


def validate_period(start: datetime | None, end: datetime | None) -> None:
    if start is not None and end is not None and start >= end:
        raise InvalidLessonError("invalid_range")


def requires_mark(status: str, ends_at: datetime, now: datetime) -> bool:
    return status == PLANNED and ends_at <= now


def complete(status: str) -> str:
    if status not in {PLANNED, "completed"}:
        raise InvalidLessonError("invalid_status")

    return "completed"


def requires_confirmation[T: Hashable](overlaps: list[T], confirmed: tuple[T, ...]) -> bool:
    return bool(overlaps) and set(overlaps) != set(confirmed)

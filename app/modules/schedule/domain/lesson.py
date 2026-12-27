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

            if start.second or start.microsecond:
                raise InvalidLessonError("invalid_start")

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


def cancel(status: str) -> str:
    if status not in {PLANNED, "cancelled"}:
        raise InvalidLessonError("invalid_status")

    return "cancelled"


def can_edit(status: str, starts_at: datetime, in_series: bool, now: datetime) -> bool:
    return status == PLANNED and (not in_series or starts_at >= now)


@dataclass(frozen=True, slots=True)
class LessonEdit:
    starts_at: datetime | None
    duration: int | None
    price: int | None
    following: bool
    topic: str | None = None

    def validate(self, in_series: bool, weekly_change: bool = False) -> None:
        if (self.following and not in_series) or (weekly_change and not self.following):
            raise InvalidLessonError("invalid_scope")

        if (
            self.starts_at is None
            and self.duration is None
            and self.price is None
            and self.topic is None
            and not weekly_change
        ):
            raise InvalidLessonError("empty_update")

    def revised_price(self, price: int, paid: bool) -> int:
        if self.price is None or (self.following and paid):
            return price

        return self.price

    def revise(
        self, current: Interval, start: datetime, price: int, in_series: bool, now: datetime
    ) -> Interval:
        duration = self.duration

        if duration is None:
            duration = (current.ends_at - current.starts_at) // timedelta(minutes=1)

        slot = Interval.plan(start, duration, price)

        if in_series and slot.starts_at < now:
            raise InvalidLessonError("past_occurrence")

        return slot

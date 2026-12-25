"""Временные границы и результат индивидуального занятия."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.core.rules import RuleError, validate_terms


@dataclass(frozen=True, slots=True)
class Interval:
    starts_at: datetime
    ends_at: datetime

    @classmethod
    def plan(cls, starts_at: datetime, duration: int, price: int) -> Interval:
        if starts_at.utcoffset() is None or starts_at.second or starts_at.microsecond:
            raise RuleError("invalid_start")

        validate_terms(duration, price)

        try:
            start = starts_at.astimezone(UTC)

            return cls(start, start + timedelta(minutes=duration))
        except OverflowError as error:
            raise RuleError("invalid_start") from error


def requires_mark(status: str, ends_at: datetime, now: datetime) -> bool:
    return status == "planned" and ends_at <= now


def complete(status: str) -> str:
    if status not in {"planned", "completed"}:
        raise RuleError("invalid_status")

    return "completed"

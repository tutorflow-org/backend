"""Доступность попытки, пределы времени и переходы после сдачи."""

from datetime import datetime, timedelta

from .cards import InvalidAssessmentError


def deadline(due: datetime | None, timer: datetime | None) -> datetime | None:
    if due is None or timer is None:
        return due or timer

    return min(due, timer)


def start_timer(now: datetime, minutes: int | None) -> datetime | None:
    return now + timedelta(minutes=minutes) if minutes else None


def require_access(archived: bool, cancelled: bool, due: datetime | None, now: datetime) -> None:
    if archived or cancelled:
        raise InvalidAssessmentError("assessment_closed")

    if due is not None and due <= now:
        raise InvalidAssessmentError("assessment_expired")


def require_available(used: int, allowed: int) -> None:
    if used >= allowed:
        raise InvalidAssessmentError("attempts_exhausted")


def check_revision(expected: int, current: int) -> None:
    if current != expected:
        raise InvalidAssessmentError("assessment_changed")


def check_limit(current: int, new_limit: int) -> None:
    if not current <= new_limit <= 100:
        raise InvalidAssessmentError("invalid_attempt_limit")

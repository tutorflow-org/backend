"""Доступность приглашения, смена получателя и пересечения в календаре."""

from datetime import datetime, timedelta
from uuid import UUID


INVITATION_LIFETIME = timedelta(days=7)


def invitation_state(account_id: UUID | None, expires_at: datetime, now: datetime) -> str:
    if account_id is not None:
        return "connected"

    return "pending" if now < expires_at else "expired"


def may_change_connection(action: str, state: str, archived: bool) -> bool:
    if action == "disconnect":
        return state == "connected"

    if action == "revoke":
        return state == "pending"

    return action == "issue" and not archived and state != "connected"


def overlapping_lessons(intervals: list[tuple[datetime, datetime, UUID]]) -> set[UUID]:
    overlaps: set[UUID] = set()
    furthest: tuple[datetime, UUID] | None = None

    for start, end, lesson_id in sorted(intervals):
        if furthest and start < furthest[0]:
            overlaps.update((furthest[1], lesson_id))

        if furthest is None or end > furthest[0]:
            furthest = end, lesson_id

    return overlaps

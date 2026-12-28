"""Моменты напоминаний относительно начала конкретного урока."""

from datetime import datetime, timedelta


INTERVALS = {"day": timedelta(days=1), "hour": timedelta(hours=1)}


def due_at(
    kind: str, start: datetime, now: datetime, available: datetime, enabled: datetime | None
) -> datetime | None:
    if enabled is None or start <= now:
        return None

    instant = start - INTERVALS[kind]

    if max(available, enabled) < instant <= now:
        return instant

    return None

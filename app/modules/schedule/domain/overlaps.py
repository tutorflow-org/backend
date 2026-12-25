"""Пересечения предложенных интервалов между собой и с остальным расписанием."""

from bisect import bisect_left
from datetime import datetime
from uuid import UUID

from .lesson import Interval


def conflict_ids(proposed: dict[UUID, Interval], existing: dict[UUID, Interval]) -> set[UUID]:
    ordered = sorted(proposed, key=lambda key: proposed[key].starts_at)
    starts: list[datetime] = []
    latest_ends: list[datetime] = []
    found: set[UUID] = set()
    furthest = None

    for key in ordered:
        slot = proposed[key]

        if furthest is not None and slot.starts_at < proposed[furthest].ends_at:
            found.update((key, furthest))

        if furthest is None or slot.ends_at > proposed[furthest].ends_at:
            furthest = key

        starts.append(slot.starts_at)
        latest_ends.append(proposed[furthest].ends_at)

    for key, slot in existing.items():
        count = bisect_left(starts, slot.ends_at)

        if key not in proposed and count and slot.starts_at < latest_ends[count - 1]:
            found.add(key)

    return found

"""Раскрытие повторов в окне ученика без записи будущих уроков в расписание."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta

from ..domain import PLANNED, occurrence, series_zone
from .ports import StudentLesson, StudentSeries
from .recurrence import available_dates, occurrence_id


def _project_series(
    template: StudentSeries, start: datetime, end: datetime | None
) -> Iterator[StudentLesson]:
    zone = series_zone(template.timezone)
    cursor = template.generated_until + timedelta(days=1)
    earliest = (start - timedelta(minutes=template.duration)).astimezone(zone).date()

    if end is not None:
        through = end.astimezone(zone).date()
    else:
        first = max(cursor, earliest)
        horizon = min(timedelta(weeks=2 + len(template.excluded)), date.max - first)
        through = first + horizon

    index = template.next_index

    while cursor <= through:
        last = cursor + min(through - cursor, timedelta(days=3660))
        dates = available_dates(template, cursor, last, zone)

        for offset, day in enumerate(dates, index):
            if day < earliest:
                continue

            slot = occurrence(day, template.starts_at, zone, template.duration, 0)

            if slot.ends_at <= start or (end is not None and slot.starts_at >= end):
                continue

            yield StudentLesson(
                occurrence_id(template.id, offset, day),
                slot.starts_at,
                slot.ends_at,
                PLANNED,
                topic=template.topic,
            )

            if end is None:
                return

        if last == through:
            return

        index += len(dates)
        cursor = last + timedelta(days=1)


def project_lessons(
    series: list[StudentSeries], start: datetime, end: datetime | None
) -> list[StudentLesson]:
    return [row for template in series for row in _project_series(template, start, end)]

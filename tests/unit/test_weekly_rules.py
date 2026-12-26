"""Местные даты серии и перевод часов без обращения к базе."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.modules.schedule.domain import (
    Interval,
    InvalidLessonError,
    series_zone,
    shift_start,
    weekly_intervals,
)


NOW = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.mark.br(id="BR-013")
def test_weekly_hour_survives_dst_and_shift_preserves_local_time():
    zone = series_zone("Europe/Berlin")
    first = Interval.plan(datetime(2027, 3, 21, 17, tzinfo=zone), 60, 0)
    slots = weekly_intervals(first, date(2027, 3, 28), zone, NOW)

    assert [slot.starts_at.hour for slot in slots] == [16, 15]

    target = first.starts_at + timedelta(hours=1)
    moved = shift_start(slots[1].starts_at, first.starts_at, target, zone)

    assert moved.astimezone(zone).hour == 18


@pytest.mark.br(id="BR-013")
def test_nonexistent_local_hour_rejects_the_series():
    zone = series_zone("Europe/Berlin")
    first = Interval.plan(datetime(2027, 3, 21, 2, 30, tzinfo=zone), 30, 0)

    with pytest.raises(InvalidLessonError, match="invalid_start"):
        weekly_intervals(first, date(2027, 3, 28), zone, NOW)


@pytest.mark.parametrize(
    ("start", "end"),
    [(-1, 1), (0, -1), (0, 7 * 260)],
    ids=["previous-day", "reversed", "unbounded-batch"],
)
def test_invalid_batch_has_no_partial_result(start, end):
    first = Interval.plan(NOW + timedelta(days=start), 60, 0)

    with pytest.raises(InvalidLessonError, match="invalid_series"):
        weekly_intervals(first, NOW.date() + timedelta(days=end), series_zone("UTC"), NOW)


@pytest.mark.br(id="BR-013")
def test_changing_only_anchor_offset_keeps_other_local_times():
    zone = series_zone("Europe/Berlin")
    anchor = datetime(2027, 10, 31, 0, 30, tzinfo=UTC)
    other = datetime(2027, 10, 31, 1, 45, tzinfo=UTC)
    target = anchor + timedelta(hours=1)

    assert shift_start(anchor, anchor, target, zone) == target
    assert shift_start(other, anchor, target, zone) == other
    assert shift_start(other, anchor, target + timedelta(hours=1), zone) == other + timedelta(
        hours=1
    )

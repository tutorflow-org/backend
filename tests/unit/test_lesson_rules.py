"""Проверки интервалов и результата без базы данных."""

from datetime import UTC, datetime, timedelta, timezone
from random import Random
from uuid import UUID

import pytest

from app.modules.schedule.domain import (
    Interval,
    InvalidLessonError,
    complete,
    conflict_ids,
    requires_mark,
)


@pytest.mark.br(id="BR-016")
def test_cross_midnight_and_exact_end():
    slot = Interval.plan(datetime.fromisoformat("2026-12-01T23:59+07:00"), 37, 0)

    assert slot.ends_at == datetime(2026, 12, 1, 17, 36, tzinfo=UTC)
    assert not requires_mark("planned", slot.ends_at, slot.ends_at - timedelta(microseconds=1))
    assert requires_mark("planned", slot.ends_at, slot.ends_at)
    assert not requires_mark(complete("planned"), slot.ends_at, slot.ends_at)

    with pytest.raises(InvalidLessonError):
        complete("cancelled")


@pytest.mark.parametrize(
    ("duration", "price", "expected"),
    [
        (0, 100, "invalid_duration"),
        (721, 0, "invalid_duration"),
        (60, -1, "invalid_price"),
        (60, 1000000, "invalid_price"),
        (60, None, "invalid_price"),
    ],
    ids=["zero-length", "over-twelve-hours", "negative-price", "price-limit", "missing-price"],
)
@pytest.mark.br(id="BR-009")
def test_lesson_always_requires_valid_terms(duration, price, expected):
    with pytest.raises(InvalidLessonError, match=f"^{expected}$"):
        Interval.plan(datetime(2026, 1, 1, tzinfo=UTC), duration, price)


def test_interval_requires_whole_minutes_after_conversion_to_utc():
    start = datetime(2027, 1, 6, 10, tzinfo=timezone(timedelta(seconds=30)))

    with pytest.raises(InvalidLessonError, match="invalid_start"):
        Interval.plan(start, 60, 0)


@pytest.mark.br(id="BR-015")
def test_conflicts_match_pairwise_intersections_after_replacing_moved_lessons():
    random = Random(2511)
    day = datetime(2027, 1, 1, tzinfo=UTC)


    def intervals(count):
        result = {}

        for index in range(count):
            start = day + timedelta(minutes=random.randrange(140))
            result[UUID(int=index)] = Interval.plan(start, random.randint(1, 40), 0)

        return result


    for _ in range(200):
        proposed = intervals(random.randrange(1, 15))
        existing = intervals(random.randrange(2, 28))
        updated = existing | proposed
        expected = {
            other_id
            for key, slot in proposed.items()
            for other_id, other in updated.items()
            if key != other_id and slot.starts_at < other.ends_at and other.starts_at < slot.ends_at
        }

        assert conflict_ids(proposed, existing) == expected

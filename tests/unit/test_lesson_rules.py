"""Проверки интервалов и результата без базы данных."""

from datetime import UTC, datetime, timedelta

import pytest

from app.modules.schedule.domain import Interval, InvalidLessonError, complete, requires_mark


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

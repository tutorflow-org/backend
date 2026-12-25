"""Проверки интервалов и результата без базы данных."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.rules import RuleError
from app.modules.schedule.domain import Interval, complete, requires_mark


def test_cross_midnight_and_exact_end():
    slot = Interval.plan(datetime.fromisoformat("2026-12-01T23:59+07:00"), 37, 0)

    assert slot.ends_at == datetime(2026, 12, 1, 17, 36, tzinfo=UTC)
    assert not requires_mark("planned", slot.ends_at, slot.ends_at - timedelta(microseconds=1))
    assert requires_mark("planned", slot.ends_at, slot.ends_at)
    assert not requires_mark(complete("planned"), slot.ends_at, slot.ends_at)

    with pytest.raises(RuleError):
        complete("cancelled")

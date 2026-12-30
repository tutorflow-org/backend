"""Проверка порогов оценивания и граничного момента срока сдачи."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.modules.homework.domain import Evaluation, InvalidHomeworkError, Work


@pytest.mark.br(id="BR-027")
def test_scales_preserve_half_points_without_rounding_or_conversion():
    for method, maximum, valid, invalid in (
        ("points", Decimal("3.5"), ["0", "1.5", "3.5"], ["-0.5", "1.2", "4"]),
        ("mark", None, ["1", "5"], ["0", "3.5", "6"]),
        ("pass", None, ["0", "1"], ["0.5", "2"]),
    ):
        evaluation = Evaluation("solution", method, maximum)

        evaluation.validate()

        for value in valid:
            evaluation.check_result(Decimal(value))

        for value in invalid:
            with pytest.raises(InvalidHomeworkError, match="invalid_grade"):
                evaluation.check_result(Decimal(value))

    for invalid_scale in (
        Evaluation("check", "mark", None),
        Evaluation("solution", "pass", Decimal(2)),
        Evaluation("solution", "points", Decimal("0.3")),
    ):
        with pytest.raises(InvalidHomeworkError, match="invalid_scale"):
            invalid_scale.validate()


@pytest.mark.br(id="BR-026")
@pytest.mark.br(id="BR-028")
def test_accept_only_completed_files_before_deadline():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    rules = Work("assigned", now, False, False, True, Evaluation("solution", "pass", None))
    before = now - timedelta(microseconds=1)
    files = tuple(uuid4() for _ in range(5))

    rules.check_answer("", files, False, before)

    with pytest.raises(InvalidHomeworkError, match="invalid_files"):
        rules.check_answer("text", (*files, uuid4()), False, before)

    with pytest.raises(InvalidHomeworkError, match="deadline_passed"):
        rules.check_answer("", files, False, now)

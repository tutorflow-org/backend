"""Проверки имени и независимых подсказок карточки."""

import pytest

from app.modules.students.domain import InvalidStudentError
from app.modules.students.domain.student import Student


@pytest.mark.br(id="BR-008")
@pytest.mark.br(id="BR-009")
def test_optional_price_does_not_make_student_free():
    assert Student("  Саша  ").name == "Саша"
    assert Student("Саша").price is None
    assert Student("Саша", duration=1, price=0).price == 0
    assert Student("Саша", 720, 999999).duration == 720


@pytest.mark.parametrize(
    ("name", "duration", "price"),
    [
        ("   ", None, None),
        ("Саша", 0, None),
        ("Саша", 721, None),
        ("Саша", 60, -1),
        ("Саша", 45, 1000000),
    ],
    ids=["blank-name", "zero-length", "over-twelve-hours", "negative-price", "price-limit"],
)
@pytest.mark.br(id="BR-008")
@pytest.mark.br(id="BR-009")
def test_invalid_student_terms(name, duration, price):
    with pytest.raises(InvalidStudentError):
        Student(name, duration, price)

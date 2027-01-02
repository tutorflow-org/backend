"""Границы автопроверки, форматов ответа и ручной оценки."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.modules.assessments.domain import (
    InvalidAssessmentError,
    automatic,
    inspect_cards,
    mark,
    validate_answer,
)


@pytest.mark.br(id="BR-027")
def test_short_answers_preserve_spelling_and_allow_multiple_keys():
    card = {"kind": "short", "keys": ["Орёл", "Орла"], "max_points": 2}

    assert automatic(card, {"text": " ОРЁЛ "}) == 2
    assert automatic(card, {"text": "Орла"}) == 2
    assert automatic(card, {"text": "орел"}) == 0
    assert automatic(card | {"manual": True}, {"text": "Орёл"}) is None
    assert automatic(card | {"keys": []}, {"text": "Орёл"}) is None


@pytest.mark.br(id="BR-027")
def test_multiple_requires_exact_set_and_cannot_repeat_an_option():
    card = {"kind": "multiple", "options": ["А", "Б", "В"], "keys": ["А", "В"], "max_points": 1}

    assert automatic(card, {"selected": ["В", "А"]}) == 1
    assert automatic(card, {"selected": ["А"]}) == 0
    assert automatic(card, {"selected": ["А", "Б", "В"]}) == 0

    with pytest.raises(InvalidAssessmentError, match="invalid_answer"):
        validate_answer(card, {"selected": ["А", "А"]})


@pytest.mark.br(id="BR-027")
def test_manual_points_cannot_exceed_maximum_or_split_exam_points():
    card = {"max_points": 2}

    for rule, points in ((card, 2.5), (card | {"origin": {"source": "ФИПИ"}}, 1.5)):
        with pytest.raises(InvalidAssessmentError, match="invalid_points"):
            mark(rule, {}, points, None, datetime.now(UTC), uuid4())


@pytest.mark.br(id="BR-019")
def test_invalid_file_reference_cannot_enter_a_draft():
    with pytest.raises(InvalidAssessmentError, match="invalid_block"):
        inspect_cards([{"blocks": [{"kind": "file", "value": "bad-id"}]}])


@pytest.mark.br(id="BR-027")
@pytest.mark.parametrize(
    ("mode", "key", "supplied", "credit"),
    [
        ("number", "-0,25", "−,250", 1),
        ("number", "0", "−0.000", 1),
        ("number", "12", "0012,00", 1),
        ("number", "1.000000000000000001", "1", 0),
        ("digits", "135", "531", 1),
        ("multi", "13", "331", 0),
        ("pairs", "312", "132", 0),
        ("seq", "0123", "123", 0),
        (None, "−1,2", "-1.2", 1),
        (None, "001", "1", 0),
        (None, "А,Б", "А.Б", 0),
    ],
    ids=[
        "minus",
        "negative-zero",
        "decimal",
        "precision",
        "unordered",
        "repeated",
        "pairs",
        "sequence",
        "short",
        "code",
        "word",
    ],
)
def test_short_answers_follow_the_answer_format(mode, key, supplied, credit):
    card = {"kind": "short", "origin": {"mode": mode}, "keys": [key], "max_points": 1}

    assert automatic(card, {"text": supplied}) == credit

"""Проверка прав двух ролей и независимого оценивания без подключения к БД."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.modules.learning.api.schemas import LearningChange, LearningView
from app.modules.learning.application import LearningService
from app.modules.learning.domain import InvalidChangeError, catalog, issue, revise, visible
from app.modules.learning.domain.rules import check_progress, points, positions


def test_practice_bank_covers_every_position():
    bank, variants = catalog()

    assert len(variants) == 5
    assert sum(len(v["items"]) for v in variants.values()) == 105
    assert all(
        bank[id]["position"] == i for v in variants.values() for i, id in enumerate(v["items"], 1)
    )
    assert points(bank[2], ["+003.00"]) == 1
    assert points(bank[3], ["1/4", "0,25"]) == 1


def test_submission_hides_answers_until_allowed_and_locks_revealed_response():
    bank, _ = catalog()
    work = {
        "id": "template",
        "title": "Проверка",
        "items": [2, 2],
        "ready": True,
        "reveal": "end",
        "format": "test",
    }
    member = {"owner": "t", "card": "s", "recipient": "u", "archived": False}
    today = "2026-12-27"
    first = issue(
        {"id": 10, "source": "template", "recipient": "u", "reveal": "instant"},
        {"template": work},
        member,
        today,
        bank,
    )
    progress = {"started": True, "done": False, "saved": {"2": ["3"]}, "marks": [], "cursor": 1}
    current = revise(first, {"id": 10, "revision": 1, "progress": progress}, False, today, bank)

    assert visible(current, False, today, bank)["corrections"] == {"2": ["3"]}
    assert visible(current, True, today, bank)["saved"] == {}

    bad = progress | {"saved": {"2": ["4"]}}

    with pytest.raises(InvalidChangeError, match="answer_locked"):
        revise(current, {"revision": 2, "progress": bad}, False, today, bank)

    final = revise(
        current,
        {"revision": 2, "progress": progress | {"done": True, "saved": {"2": ["3"], "-2": ["0"]}}},
        False,
        today,
        bank,
    )

    assert visible(final, True, today, bank)["scores"] == {"2": 1, "-2": 0}


def test_only_teacher_can_grade_a_finished_attempt():
    bank, _ = catalog()
    current = {"id": 10, "revision": 2, "items": [2], "format": "test", "done": True, "reviews": {}}
    grade = {"revision": 2, "question": 2, "grade": {"points": 1, "comment": "Проверено"}}

    with pytest.raises(InvalidChangeError):
        revise(current, grade, False, "2026-12-27", bank)

    updated = revise(current, grade, True, "2026-12-27", bank)

    assert updated["reviews"]["2"] == [grade["grade"]]

    with pytest.raises(InvalidChangeError, match="learning_changed"):
        revise(updated, grade, True, "2026-12-27", bank)


def test_wrong_recipient_and_foreign_positions_are_rejected():
    with pytest.raises(InvalidChangeError, match="not_connected"):
        issue({"recipient": "other"}, {}, {"recipient": "u", "archived": False}, "2026-12-27", {})

    with pytest.raises(InvalidChangeError):
        check_progress({"cursor": 0, "saved": {"9": ["1"]}}, positions([1]))


def test_draft_does_not_change_after_deadline():
    bank, _ = catalog()
    item = {
        "revision": 1,
        "due": "2026-12-26",
        "started": True,
        "done": False,
        "format": "test",
        "items": [2],
        "saved": {"2": ["3"]},
        "reveal": "end",
    }

    assert visible(item, False, "2026-12-27", bank)["submittedOn"] == "2026-12-26"

    with pytest.raises(InvalidChangeError):
        revise(item, {"revision": 1, "progress": {}}, False, "2026-12-27", bank)


def test_practice_catalog_contains_no_student_keys():
    service = LearningService(None, lambda: datetime.now(UTC), *catalog())

    assert all(not q["correct"] for q in service.catalog(False)["questions"])
    assert service.catalog(True)["questions"][0]["correct"]

    body = LearningChange.model_validate(
        {
            "revision": 0,
            "settings": {
                "portrait": None,
                "templates": [
                    {
                        "id": str(uuid4()),
                        "title": "Черновик",
                        "items": [],
                        "format": "test",
                        "ready": False,
                        "reveal": "never",
                        "exam": "ЕГЭ",
                        "subject": "Русский язык",
                    }
                ],
            },
        }
    )
    view = LearningView(revision=1, members=[], attempts={}, settings=body.settings, deliveries=[])

    assert view.settings.templates[0].title == "Черновик"

"""Как репетитор различает исправленные позиции, повторные ошибки и пропуски."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.modules.progress.domain import Result, summarize


@pytest.mark.br(id="BR-032")
def test_feedback_compares_only_graded_attempts_from_the_same_issue():
    first = Result(
        id=uuid4(),
        title="Причастия",
        status="graded",
        due_at=None,
        grade=1,
        maximum=4,
        grading="points",
        version_id=uuid4(),
        issue_id=uuid4(),
        attempt=1,
        review_positions=(1, 2, 3),
    )
    second = replace(
        first, id=uuid4(), attempt=2, grade=2, review_positions=(1,), skipped_positions=(3,)
    )
    ungraded = replace(
        first, id=uuid4(), attempt=3, grade=None, status="submitted", review_positions=()
    )
    other = replace(first, id=uuid4(), issue_id=uuid4(), grade=4, review_positions=())
    results = [first, second, ungraded, other]
    now = datetime.now(UTC)
    summary = summarize(0, 0, results, now, learner=False)

    assert summary.assignments == 2 and summary.results == results
    assert summary.best == [second.id, other.id]
    assert summary.check == [ungraded.id]
    assert any("№ 1 — снова" in line for line in summary.next_steps)
    assert any("№ 3 — попробовать пропущенные" in line for line in summary.next_steps)
    assert [line for line in summary.next_steps if "исправить" in line] == [
        "«Причастия» № 2 — получилось исправить."
    ]
    assert not any(
        "Проверить сданные" in line
        for line in summarize(0, 0, results, now, learner=True).next_steps
    )

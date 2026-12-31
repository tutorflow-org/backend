"""Выборки главной страницы, доступных занятий и работ для обеих ролей."""

from datetime import timedelta

import pytest

from tests.integration.student_steps import plan
from tests.integration.test_assessments import (
    FREE,
    SHORT,
    assign,
    connect,
    create,
    put_answer,
    view,
)
from tests.integration.test_connections import accept, change, issue, participant, register_student


async def lesson_action(case, lesson, action):
    response = await case.command(f"/api/lessons/{lesson}/{action}")

    assert response.status_code == 200, response.text


@pytest.mark.br(id="BR-016")
async def test_overview_keeps_unmarked_history_and_lessons_crossing_monday(case):
    await case.register()

    student = await case.add_student()
    unmarked = await plan(case, student, "2026-11-20T12:00Z")
    previous = await plan(case, student, "2026-11-29T20:00Z")
    overnight = await plan(case, student, "2026-11-29T23:30Z")
    current = await plan(case, student, "2026-11-30T08:00Z")
    cancelled = await plan(case, student, "2026-11-30T12:00Z")
    future = await plan(case, student, "2026-12-08T10:00Z")

    for lesson in (previous, overnight, current):
        await lesson_action(case, lesson, "complete")

    await lesson_action(case, cancelled, "cancel")

    period = "/api/lessons?start=2026-11-30T00:00Z"
    overview = await view(case, period + "&scope=overview")

    assert [row["id"] for row in overview] == [unmarked, overnight, current, future]
    assert [row["id"] for row in overview if row["requires_mark"]] == [unmarked]
    assert [row["id"] for row in await view(case, period)] == [
        overnight,
        current,
        cancelled,
        future,
    ]


@pytest.mark.br(id="BR-016")
async def test_attention_only_contains_missing_marks_and_outstanding_payments(case):
    await case.register()

    student = await case.add_student()
    debt = await plan(case, student, "2026-11-15T10:00Z")
    paid = await plan(case, student, "2026-11-30T09:00Z")
    free = await plan(case, student, "2026-11-30T12:00Z", price=0)
    cancelled = await plan(case, student, "2026-11-30T14:00Z")
    unmarked = await plan(case, student, "2026-11-30T23:00Z", price=0)

    await plan(case, student, "2026-12-01T00:00Z")
    await plan(case, student, "2026-12-02T10:00Z")

    for lesson in (debt, paid, free):
        await lesson_action(case, lesson, "complete")

    await lesson_action(case, paid, "mark-paid")
    await lesson_action(case, cancelled, "cancel")

    path = "/api/lessons?scope=attention"
    rows = await view(case, path)

    assert [row["id"] for row in rows] == [debt, unmarked]
    assert [row["requires_mark"] for row in rows] == [False, True]
    assert await view(case, path + "&offset=1&limit=1") == rows[1:]

    await lesson_action(case, debt, "mark-paid")
    await lesson_action(case, unmarked, "complete")

    assert await view(case, path) == []


@pytest.mark.br(id="BR-021")
async def test_assignable_matches_test_assignment_for_the_current_connection(case):
    await case.register()

    student = await case.add_student()
    ended = await plan(case, student, "2026-11-30T23:00Z")
    upcoming = await plan(case, student, "2026-12-01T10:00Z")
    path = "/api/lessons?scope=assignable"
    test = await create(case, [SHORT])
    invitation = await issue(case, student)

    assert await view(case, path) == []

    async with participant(case) as pupil:
        await register_student(pupil, invitation["token"])
        assert (await accept(pupil, invitation)).status_code == 200

        connection = invitation["id"]
        recipient = {"student_id": student, "connection_id": connection}
        created = await case.command(
            "/api/lessons",
            {"student_id": student, "starts_at": "2026-12-02T09:00Z", "duration": 60, "price": 0},
        )

        assert (
            created.status_code == 201 and created.json()["assignment_connection_id"] == connection
        )

        new = created.json()["id"]
        rows = await view(case, path)

        assert [row["id"] for row in rows] == [upcoming, new]
        assert all(row["assignment_connection_id"] == connection for row in rows)
        assert (await view(case, f"/api/lessons/{ended}"))["assignment_connection_id"] is None
        assert (await view(case, f"/api/lessons/{upcoming}"))[
            "assignment_connection_id"
        ] == connection

        denied = await assign(case, test, [recipient], lesson_id=ended)

        assert denied.status_code == 409 and denied.json()["code"] == "assessment_recipient"
        assert await view(pupil, "/api/student/test-issues") == []

        for lesson in (upcoming, new):
            assert (await assign(case, test, [recipient], lesson_id=lesson)).status_code == 200

        assert {item["lesson_id"] for item in await view(pupil, "/api/student/test-issues")} == {
            upcoming,
            new,
        }
        assert (await change(case, student, "disconnect", connection)).status_code == 200
        assert await view(case, path) == []
        assert (await view(case, f"/api/lessons/{upcoming}"))["assignment_connection_id"] is None


@pytest.mark.br(id="BR-025")
@pytest.mark.br(id="BR-027")
async def test_submission_moves_attention_from_student_to_tutor_until_graded(case):
    await case.register()

    test = await create(case, [FREE])
    for_student = "/api/student/test-issues?attention_only=true"
    for_tutor = "/api/test-issues?attention_only=true"

    async with participant(case) as pupil:
        recipient = await connect(case, pupil)

        assert (await assign(case, test, [recipient])).status_code == 200

        [assigned] = await view(pupil, for_student)
        identifier = assigned["id"]
        path = "/api/student/test-issues/" + identifier

        assert assigned["attempt_count"] == 0
        assert await view(case, for_tutor) == []

        started = await pupil.command(path + "/start")

        assert started.status_code == 200, started.text

        attempt = path + "/attempts/" + started.json()["id"]

        assert (await put_answer(pupil, attempt, 1, {"text": "Решение"})).status_code == 200
        assert (await view(pupil, for_student))[0]["active_attempt"] == started.json()["id"]
        assert await view(case, for_tutor) == []
        assert (await pupil.command(attempt + "/submit", {})).status_code == 200
        assert await view(pupil, for_student) == []

        [pending] = await view(case, for_tutor)
        [sent] = (await view(case, path.replace("/student", "")))["attempts"]

        assert pending["id"] == identifier and pending["needs_review"]

        graded = await case.command(
            attempt.replace("/student", "") + "/grade",
            {"revision": sent["revision"], "position": 1, "points": 2},
        )

        assert graded.status_code == 200, graded.text
        assert await view(case, for_tutor) == []
        assert await view(pupil, for_student) == []
        assert (await view(pupil, "/api/student/test-issues"))[0]["best"] == 2
        assert (await view(case, "/api/test-issues"))[0]["best"] == 2


@pytest.mark.br(id="BR-026")
async def test_student_attention_excludes_cancelled_and_expired_unstarted_tests(case):
    await case.register()

    test = await create(case, [SHORT])
    path = "/api/student/test-issues"

    async with participant(case) as pupil:
        recipient = await connect(case, pupil)

        assert (
            await assign(case, test, [recipient], due_at="2026-12-01T00:05Z")
        ).status_code == 200
        assert (await assign(case, test, [recipient])).status_code == 200

        [cancelled, expiring] = await view(pupil, path + "?attention_only=true")

        assert (await case.command(f"/api/test-issues/{cancelled['id']}/cancel")).status_code == 200
        assert await view(pupil, path + "?attention_only=true&limit=1") == [expiring]

        case.clock.value += timedelta(minutes=5)

        assert await view(pupil, path + "?attention_only=true") == []
        assert len(await view(pupil, path)) == 2

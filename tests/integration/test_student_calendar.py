"""Доступ ученика по конкретной связи, границы истории и виртуальные повторы."""

from dataclasses import asdict
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.schedule import connect_calendar, next_student_lesson, student_lessons


async def plan(case, student, start, **extra):
    result = await case.command(
        "/api/lessons",
        {
            "student_id": str(student),
            "starts_at": start,
            "duration": 60,
            "price": 1835,
            **extra,
        },
    )

    assert result.status_code == 201, result.text

    return result.json()["id"]


async def connect(case, tutor, student, instant):
    async with AsyncSession(case.engine) as session, session.begin():
        await connect_calendar(session, tutor, student, instant)


async def read(case, tutor, student, connected, start, end, archived_at=None):
    async with AsyncSession(case.engine) as session:
        return await student_lessons(
            session, tutor, student, connected, start, end, case.clock.now(), archived_at
        )


@pytest.mark.br(id="BR-002")
@pytest.mark.br(id="BR-036")
async def test_connection_snapshot_distinguishes_prior_and_later_cancellations(case):
    tutor = UUID((await case.register()).json()["account_id"])
    student = UUID(await case.add_student())
    other = UUID(await case.add_student())
    joined = case.clock.now()
    ended = await plan(case, student, "2026-11-30T23:00Z")
    current = await plan(case, student, "2026-12-01T00:00Z")
    before = await plan(case, student, "2026-12-01T02:00Z")
    after = await plan(case, student, "2026-12-01T03:00Z")
    completed = await plan(case, student, "2026-12-01T04:00Z")

    await plan(case, other, "2026-12-01T05:00Z")
    await case.command(f"/api/lessons/{before}/cancel")
    await case.command(f"/api/lessons/{completed}/complete")
    await connect(case, tutor, student, joined)
    await case.command(f"/api/lessons/{current}/mark-paid")
    await case.command(f"/api/lessons/{after}/cancel")

    window = (joined - timedelta(days=1), joined + timedelta(days=1))
    lessons = await read(case, tutor, student, joined, *window)

    assert [(str(row.id), row.status) for row in lessons] == [
        (current, "planned"),
        (after, "cancelled"),
    ]
    assert set(asdict(lessons[0])) == {"id", "starts_at", "ends_at", "status", "topic"}
    assert not await read(case, uuid4(), student, joined, *window)

    async with AsyncSession(case.engine) as session:
        assert (
            await next_student_lesson(
                session, tutor, student, joined, joined + timedelta(minutes=30)
            )
            == lessons[0]
        )
        assert (
            await next_student_lesson(session, tutor, student, joined, joined + timedelta(hours=1))
            is None
        )

    assert (await case.update_lesson(ended, {"starts_at": "2026-12-01T06:00Z"})).status_code == 200
    assert (await read(case, tutor, student, joined, *window)) == lessons


@pytest.mark.br(id="BR-002")
@pytest.mark.br(id="BR-043")
async def test_actual_moved_interval_and_new_recipient_have_independent_boundaries(case):
    tutor = UUID((await case.register()).json()["account_id"])
    student = UUID(await case.add_student())
    joined = case.clock.now()
    originally_early = await plan(case, student, "2026-11-29T11:00Z")
    originally_late = await plan(case, student, "2026-12-01T09:00Z")

    assert (
        await case.update_lesson(originally_early, {"starts_at": "2026-11-30T23:30Z"})
    ).status_code == 200
    assert (
        await case.update_lesson(originally_late, {"starts_at": "2026-11-30T12:00Z"})
    ).status_code == 200
    await connect(case, tutor, student, joined)

    interval = (joined - timedelta(days=1), joined + timedelta(days=1))

    assert [str(row.id) for row in await read(case, tutor, student, joined, *interval)] == [
        originally_early
    ]

    await case.command(f"/api/lessons/{originally_early}/complete")

    future = await plan(case, student, "2026-12-01T10:00Z")
    case.clock.value += timedelta(hours=1)

    assert [row.status for row in await read(case, tutor, student, joined, *interval)] == [
        "completed",
        "planned",
    ]

    replacement = case.clock.now()

    await connect(case, tutor, student, replacement)
    assert [str(row.id) for row in await read(case, tutor, student, replacement, *interval)] == [
        future
    ]


@pytest.mark.br(id="BR-042")
@pytest.mark.br(id="BR-045")
async def test_archived_calendar_keeps_visible_history_without_restoring_skipped_lessons(case):
    tutor = UUID((await case.register()).json()["account_id"])
    student = UUID(await case.add_student())
    joined = case.clock.now()
    history = await plan(case, student, "2026-12-01T00:00Z")

    await plan(case, student, "2026-12-01T01:00Z")

    upcoming = await plan(case, student, "2026-12-02T10:00Z")

    await connect(case, tutor, student, joined)

    case.clock.value += timedelta(hours=1, minutes=30)
    paused = case.clock.now()


    async def change(action):
        token = (await case.client.get(f"/api/students/{student}/preview")).json()["token"]
        result = await case.command(
            f"/api/students/{student}/status",
            {"action": action, "token": token, "with_schedule": action == "restore"},
        )

        assert result.status_code == 200, result.text


    await change("archive")

    window = (joined, joined + timedelta(days=2))
    case.clock.value += timedelta(hours=1)

    assert [str(row.id) for row in await read(case, tutor, student, joined, *window, paused)] == [
        history
    ]
    await change("restore")
    assert [str(row.id) for row in await read(case, tutor, student, joined, *window)] == [
        history,
        upcoming,
    ]


@pytest.mark.br(id="BR-036")
@pytest.mark.br(id="BR-060")
async def test_read_only_window_matches_later_teacher_expansion_across_clock_change(case):
    tutor = UUID((await case.register()).json()["account_id"])
    student = UUID(await case.add_student())
    joined = case.clock.now()

    await plan(
        case,
        student,
        "2026-12-01T17:00+01:00",
        weekly={"timezone": "Europe/Berlin", "days": [2, 4]},
    )
    await connect(case, tutor, student, joined)

    start = datetime.fromisoformat("2028-03-20T00:00Z")
    end = datetime.fromisoformat("2028-04-02T00:00Z")
    statements = []


    def record(conn, cursor, statement, params, context, many):
        statements.append(statement.lower())


    event.listen(case.engine.sync_engine, "before_cursor_execute", record)

    try:
        lessons = await read(case, tutor, student, joined, start, end)

        async with AsyncSession(case.engine) as session:
            following = await next_student_lesson(session, tutor, student, joined, start)
    finally:
        event.remove(case.engine.sync_engine, "before_cursor_execute", record)

    assert following == lessons[0]
    assert [row.starts_at.hour for row in lessons] == [16, 16, 15, 15]
    assert statements and all(statement.lstrip().startswith("select") for statement in statements)
    assert all(
        ".price" not in statement and "payments" not in statement and "contacts" not in statement
        for statement in statements
    )

    teacher = await case.client.get(
        "/api/lessons", params={"start": start.isoformat(), "end": end.isoformat()}
    )

    assert teacher.status_code == 200, teacher.text
    assert [(str(row.id), row.starts_at) for row in lessons] == [
        (row["id"], datetime.fromisoformat(row["starts_at"])) for row in teacher.json()
    ]


@pytest.mark.br(id="BR-002")
@pytest.mark.br(id="BR-043")
async def test_aborted_rebinding_does_not_hide_existing_recipient_history(case):
    tutor = UUID((await case.register()).json()["account_id"])
    student = UUID(await case.add_student())
    joined = case.clock.now()
    lesson = await plan(case, student, "2026-12-01T19:00Z")

    await connect(case, tutor, student, joined)
    await case.command(f"/api/lessons/{lesson}/cancel")

    case.clock.value += timedelta(minutes=5)
    later = case.clock.now()
    end = joined + timedelta(days=1)

    async with AsyncSession(case.engine) as session:
        await connect_calendar(session, tutor, student, later)
        assert not await student_lessons(session, tutor, student, later, joined, end, later)
        await session.rollback()

    retained = await read(case, tutor, student, joined, joined, end)

    assert [(str(row.id), row.status) for row in retained] == [(lesson, "cancelled")]


@pytest.mark.br(id="BR-036")
@pytest.mark.br(id="BR-060")
async def test_distant_overnight_repeat_includes_current_but_not_adjacent_windows(case):
    tutor = UUID((await case.register()).json()["account_id"])
    student = UUID(await case.add_student())
    joined = case.clock.now()

    await plan(
        case,
        student,
        "2026-12-01T23:30Z",
        weekly={"timezone": "UTC", "days": [1, 2, 3, 4, 5, 6, 7]},
    )
    await connect(case, tutor, student, joined)

    midnight = datetime.fromisoformat("2100-01-01T00:00Z")
    end = midnight + timedelta(minutes=30)
    following_start = end + timedelta(hours=23)
    (current,) = await read(case, tutor, student, joined, midnight, end)

    assert current.starts_at == midnight - timedelta(minutes=30) and current.ends_at == end
    assert not await read(case, tutor, student, joined, end, following_start)

    async with AsyncSession(case.engine) as session:
        assert await next_student_lesson(session, tutor, student, joined, midnight) == current

        following = await next_student_lesson(session, tutor, student, joined, end)

        assert following.starts_at == following_start and following.id != current.id

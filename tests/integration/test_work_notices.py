"""Лента по текущему подключению и напоминания только об ожидаемых сдачах."""

from datetime import timedelta
from uuid import UUID, uuid7

import pytest
from sqlalchemy import DateTime, literal, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.modules import accounts, homework, materials, notifications, schedule, students
from tests.integration.student_steps import transition
from tests.integration.test_connections import accept, change, issue, participant, register_student
from tests.integration.test_homework import assign, classroom, put, target
from tests.integration.test_notifications import inbox


async def kinds(case):
    return [event["kind"] for event in (await inbox(case, True))["items"]]


@pytest.mark.br(id="BR-034")
@pytest.mark.br(id="BR-035")
async def test_connected_work_delivery_and_reminders_follow_the_actual_submission(case):
    async with classroom(case) as (pupil, card, invite):
        [row] = await assign(case, target(card, invite), due_at="2026-12-02T03:00Z")
        student = "/api/student/homework/" + row["id"]
        tutor = "/api/homework/" + row["id"]
        answer = {"version": row["version"], "text": "решение"}
        tick = case.app.state.notifications.deliver_due
        [notice] = (await inbox(pupil))["items"]

        assert notice["kind"] == "homework_assigned"
        assert notice["homework_id"] == row["id"] and notice["assessment_id"] is None
        assert (await pupil.client.post("/api/notifications/read")).status_code == 204
        assert (await put(pupil, student + "/draft", answer)).status_code == 200
        assert await kinds(case) == []

        case.clock.value += timedelta(hours=3)

        await tick()
        await tick()
        assert await kinds(pupil) == ["assignment_day"]

        result = await pupil.command(student + "/submit", answer)

        assert result.status_code == 200
        assert await kinds(case) == ["homework_submitted"]
        assert await kinds(pupil) == []

        returned = await case.command(
            tutor + "/return", result.json() | {"due_at": "2026-12-02T08:00Z"}
        )

        assert returned.status_code == 200
        assert await kinds(pupil) == ["homework_returned"]

        case.clock.value += timedelta(hours=5)

        await tick()
        assert await kinds(pupil) == ["assignment_day", "homework_returned"]

        submitted = await pupil.command(student + "/submit", answer | returned.json())

        assert (
            await case.command(tutor + "/grade", submitted.json() | {"grade": 1})
        ).status_code == 200
        assert await kinds(pupil) == ["homework_graded", "homework_returned"]
        assert len([n for n in (await inbox(pupil))["items"] if n["kind"] == "assignment_day"]) == 2

        assert (await change(case, card, "disconnect", invite["id"])).status_code == 200
        assert (await inbox(pupil))["items"] == []
        assert (await inbox(case))["items"] == []


@pytest.mark.br(id="BR-035")
async def test_no_late_deadline_after_reenable_archive_or_change(case):
    async with classroom(case) as (pupil, card, invite):
        tick = case.app.state.notifications.deliver_due
        prefs = {"day": True, "hour": True, "assignment_day": False}
        [row] = await assign(case, target(card, invite), due_at="2026-12-02T01:00Z")
        path = "/api/homework/" + row["id"] + "/deadline"

        assert (await pupil.client.put("/api/me/reminders", json=prefs)).status_code == 204

        case.clock.value += timedelta(hours=1)

        await tick()

        prefs["assignment_day"] = True

        assert (await pupil.client.put("/api/me/reminders", json=prefs)).status_code == 204
        await tick()
        assert await kinds(pupil) == ["homework_assigned"]

        changed = await put(case, path, {"version": row["version"], "due_at": "2026-12-02T02:00Z"})

        assert changed.status_code == 200
        assert (await transition(case, card, "archive")).status_code == 200
        assert await kinds(pupil) == []

        case.clock.value += timedelta(hours=2)

        assert (await transition(case, card, "restore")).status_code == 200
        await tick()
        assert "assignment_day" not in await kinds(pupil)

        new = await put(case, path, changed.json() | {"due_at": "2026-12-02T04:00Z"})

        assert new.status_code == 200

        case.clock.value += timedelta(hours=1)

        await tick()
        assert "assignment_day" in await kinds(pupil)
        assert (await put(case, path, new.json() | {"due_at": None})).status_code == 200
        assert "assignment_day" not in await kinds(pupil)


@pytest.mark.br(id="BR-034")
async def test_offline_assignment_announced_only_on_connection(case):
    await case.register()

    card = await case.add_student()
    [work] = await assign(case, target(card))
    path = "/api/homework/" + work["id"] + "/content"
    updated = await put(
        case,
        path,
        {"version": work["version"], "title": "Исправлено", "instruction": "Новая версия"},
    )

    assert updated.status_code == 200
    assert await kinds(case) == []

    invite = await issue(case, card)

    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        assert await kinds(pupil) == []
        await accept(pupil, invite)
        assert await kinds(pupil) == ["homework_assigned"]


@pytest.mark.br(id="BR-034")
@pytest.mark.br(id="BR-035")
async def test_assessment_projection_stops_after_first_submission(case):
    async with classroom(case) as (pupil, card, invite):
        owner = UUID(case.client.headers["X-Expected-Account"])
        learner = UUID(pupil.client.headers["X-Expected-Account"])
        task, attempt = uuid7(), uuid7()
        start = case.clock.now()
        due = start + timedelta(days=1, hours=2)
        directory = materials.Directory(
            students.student_directory,
            students.active_connections,
            schedule.lesson_access,
            accounts.public_names,
        )


        def feed(submitted=None, cancelled=None):
            issues = select(
                literal(task).label("id"),
                literal(owner).label("tutor_id"),
                literal(UUID(card)).label("student_id"),
                literal(UUID(invite["id"])).label("connection_id"),
                literal(start).label("issued_at"),
                literal(due).label("due_at"),
                literal(cancelled, DateTime(timezone=True)).label("cancelled_at"),
                literal(None, DateTime(timezone=True)).label("corrected_at"),
            ).subquery()
            attempts = select(
                literal(attempt).label("id"),
                literal(task).label("issue_id"),
                literal(submitted, DateTime(timezone=True)).label("submitted_at"),
                literal(submitted, DateTime(timezone=True)).label("graded_at"),
            ).subquery()
            sources = notifications.Sources(
                schedule.lesson_access,
                students.active_connections,
                students.student_directory,
                directory.deliveries(),
                notifications.WorkSources(
                    homework.homework_facts, homework.homework_events, issues, attempts
                ),
            )

            return notifications.create_notifications(
                async_sessionmaker(case.engine), sources, "test", case.clock.now
            )


        async def live(service, account):
            return [
                n.kind
                for n in (await service.list_notifications(account, 0, 100, True)).items
                if n.assessment_id == task
            ]


        issued = feed()

        assert await live(issued, learner) == ["assessment_assigned"]

        case.clock.value += timedelta(hours=2)

        await issued.deliver_due()
        assert await live(issued, learner) == ["assignment_day", "assessment_assigned"]

        first = feed(case.clock.now())

        assert await live(first, owner) == ["assessment_submitted"]
        assert await live(first, learner) == ["assessment_graded", "assessment_assigned"]
        await first.mark_read(owner, attempt)
        assert await live(first, owner) == []
        assert await live(first, learner) == ["assessment_graded", "assessment_assigned"]

        cancelled = feed(case.clock.now(), case.clock.now())

        await cancelled.deliver_due()
        await cancelled.deliver_due()
        assert (await live(cancelled, learner)).count("assessment_cancelled") == 1


@pytest.mark.br(id="BR-034")
async def test_closed_link_feed_reveals_one_message_only_to_receiver(case):
    account = UUID((await case.register()).json()["account_id"])
    item = uuid7()
    closure = select(
        literal(item).label("id"),
        literal(account).label("owner"),
        literal(case.clock.now()).label("closed_at"),
        literal("connection_closed").label("kind"),
    )
    directory = materials.Directory(
        students.student_directory,
        students.active_connections,
        schedule.lesson_access,
        accounts.public_names,
    )
    sources = notifications.Sources(
        schedule.lesson_access,
        students.active_connections,
        students.student_directory,
        directory.deliveries(),
        notifications.WorkSources(homework.homework_facts, homework.homework_events),
        closed_links=closure.union_all(closure).subquery(),
    )
    service = notifications.create_notifications(
        async_sessionmaker(case.engine), sources, "test", case.clock.now
    )
    feed = await service.list_notifications(account, 0, 10, True)

    assert feed.unread == 1

    [message] = feed.items

    assert message.id == item and message.kind == "connection_closed"
    assert message.lesson_id is message.assessment_id is message.homework_id is None
    assert not (await service.list_notifications(uuid7(), 0, 10, False)).items
    await service.mark_read(account, item)
    assert not (await service.list_notifications(account, 0, 10, True)).items

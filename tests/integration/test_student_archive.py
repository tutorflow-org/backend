"""Правки карточки и граница истории при паузе в расписании."""

from datetime import timedelta
from uuid import uuid4

import pytest


async def patch(case, student, changes, key=None):
    return await case.client.patch(
        f"/api/students/{student}", json=changes, headers={"Idempotency-Key": key or str(uuid4())}
    )


async def preview(case, student):
    result = await case.client.get(f"/api/students/{student}/preview")

    assert result.status_code == 200, result.text

    return result.json()


async def transition(case, student, action, *, schedule=False, token=None, key=None):
    return await case.command(
        f"/api/students/{student}/status",
        {
            "action": action,
            "token": token or (await preview(case, student))["token"],
            "with_schedule": schedule,
        },
        key,
    )


async def plan(case, student, start, **extra):
    result = await case.command(
        "/api/lessons",
        {
            "student_id": student,
            "starts_at": start,
            "duration": 60,
            "price": 1500,
            **extra,
        },
    )

    assert result.status_code == 201, result.text

    return result.json()["id"]


@pytest.mark.br(id="BR-008")
@pytest.mark.br(id="BR-056")
async def test_partial_student_update_keeps_other_tab_fields_and_replay_does_not_overwrite(case):
    await case.register()

    student = await case.add_student()
    key = str(uuid4())
    changes = {"notes": "Первая запись", "duration": 38, "price": 0}

    assert (await patch(case, student, changes, key)).status_code == 200
    assert (
        await patch(case, student, {"name": "  Мария ", "contacts": "связь"})
    ).status_code == 200
    assert (await patch(case, student, {"notes": "Вторая запись"})).status_code == 200

    latest = (await patch(case, student, changes, key)).json()

    assert latest == {
        "id": student,
        "name": "Мария",
        "duration": 38,
        "price": 0,
        "contacts": "связь",
        "notes": "Вторая запись",
        "archived_at": None,
    }
    assert (await patch(case, student, {"price": None})).json()["price"] is None

    for invalid in ({}, {"name": None}, {"name": " "}, {"archived_at": None}, {"price": True}):
        assert (await patch(case, student, invalid)).status_code == 422


@pytest.mark.br(id="BR-042")
async def test_empty_student_deletion_rechecks_card_and_recovers_response(case):
    await case.register()

    student = await case.add_student()
    token = (await preview(case, student))["token"]

    await patch(case, student, {"contacts": "Новая запись"})
    assert (await transition(case, student, "delete", token=token)).status_code == 409

    key = str(uuid4())
    current = (await preview(case, student))["token"]

    for _ in range(2):
        deleted = await transition(case, student, "delete", token=current, key=key)

        assert deleted.json() == {"id": student}

    assert (await case.client.get(f"/api/students/{student}")).status_code == 404


@pytest.mark.br(id="BR-042")
@pytest.mark.br(id="BR-064")
async def test_archive_boundary_keeps_old_history_and_never_resurrects_elapsed_lessons(case):
    await case.register()

    student = await case.add_student()
    old = await plan(case, student, "2026-11-30T23:00Z")
    current = await plan(case, student, "2026-12-01T00:00Z")
    next_lesson = await plan(case, student, "2026-12-02T09:00Z")
    stale = (await preview(case, student))["token"]

    assert (await case.command(f"/api/lessons/{current}/mark-paid")).status_code == 200
    assert (await transition(case, student, "archive", token=stale)).status_code == 409
    assert (await preview(case, student))["payments"] == [1500]
    assert (await transition(case, student, "delete")).status_code == 409
    assert (await transition(case, student, "archive")).status_code == 200
    assert (await case.client.get("/api/students")).json() == []
    assert (await case.client.get("/api/students?archived=true")).json()[0]["id"] == student
    assert (await case.client.get("/api/lessons")).json() == []
    assert (await patch(case, student, {"name": "Не менять"})).status_code == 409
    assert (await case.command(f"/api/lessons/{old}/complete")).status_code == 200
    assert (await case.command(f"/api/lessons/{old}/mark-paid")).status_code == 200

    case.clock.value += timedelta(hours=2)

    assert (await case.command(f"/api/lessons/{current}/complete")).status_code in {404, 409}

    history = (await case.client.get(f"/api/lessons?student_id={student}")).json()

    assert [row["id"] for row in history] == [old]
    assert (await transition(case, student, "restore", schedule=True)).status_code == 200
    assert {row["id"] for row in (await case.client.get("/api/lessons")).json()} == {
        old,
        next_lesson,
    }

    ledger = await case.client.get(
        "/api/finances/paid?month=2026-12", headers={"X-Timezone": "UTC"}
    )

    assert ledger.json()["total"] == 3000, ledger.text
    assert {row["lesson_id"]: row["read_only"] for row in ledger.json()["items"]} == {
        old: False,
        current: True,
    }


@pytest.mark.br(id="BR-042")
@pytest.mark.br(id="BR-015")
async def test_restore_rechecks_conflicts_and_skip_schedule_survives_another_break(case):
    await case.register()

    student = await case.add_student()
    other = await case.add_student("Маша")

    await plan(case, student, "2026-12-02T09:00Z")
    assert (await transition(case, student, "archive")).status_code == 200

    initial = await preview(case, student)

    assert not initial["conflicts"]

    other_lesson = await plan(case, other, "2026-12-02T09:30Z")

    assert (
        await transition(case, student, "restore", schedule=True, token=initial["token"])
    ).status_code == 409
    assert len((await preview(case, student))["conflicts"]) == 1
    assert (await transition(case, student, "restore")).status_code == 200

    case.clock.value += timedelta(seconds=1)

    assert (await transition(case, student, "archive")).status_code == 200
    assert not (await preview(case, student))["upcoming"]
    assert (await transition(case, student, "restore", schedule=True)).status_code == 200
    assert [row["id"] for row in (await case.client.get("/api/lessons")).json()] == [other_lesson]


@pytest.mark.br(id="BR-042")
@pytest.mark.br(id="BR-060")
async def test_open_series_returns_after_long_break_with_distant_conflict(case):
    await case.register()

    student = await case.add_student()
    other = await case.add_student("Маша")

    await plan(case, student, "2026-12-01T10:00Z", weekly={"timezone": "UTC", "days": [2, 4]})
    assert (await transition(case, student, "archive")).status_code == 200

    case.clock.value += timedelta(days=280)

    await case.sign_in()

    start = case.clock.value + timedelta(weeks=40, hours=10)

    await plan(case, other, start.isoformat())

    outcome = await preview(case, student)

    assert outcome["weekdays"] == [2, 4]
    assert len(outcome["conflicts"]) == 1
    assert outcome["conflicts"][0]["starts_at"] == start.isoformat().replace("+00:00", "Z")
    assert (
        await transition(case, student, "restore", schedule=True, token=outcome["token"])
    ).status_code == 200

    visible = (await case.client.get(f"/api/lessons?student_id={student}")).json()

    assert visible and all(
        row["starts_at"][:10] >= case.clock.value.date().isoformat() for row in visible
    )

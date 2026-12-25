"""Границы серии, её история и атомарное подтверждение конфликтов."""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from app.modules.schedule.application import UpdateLesson
from app.modules.schedule.infrastructure import SqlLessons


@pytest.fixture
async def weekly(case):
    await case.register()

    return {
        "student_id": await case.add_student(),
        "starts_at": "2026-12-03T17:00:00+07:00",
        "duration": 60,
        "price": 1500,
        "weekly": {"until": "2026-12-24", "timezone": "Asia/Krasnoyarsk"},
    }


async def schedule(case):
    response = await case.client.get("/api/lessons")

    assert response.status_code == 200, response.text

    return response.json()


async def create_series(case, weekly):
    response = await case.command("/api/lessons", weekly)

    assert response.status_code == 201, response.text

    return await schedule(case)


@pytest.mark.br(id="BR-013")
async def test_last_local_day_is_included_and_retry_does_not_duplicate(case, weekly):
    key = str(uuid4())
    body = weekly | {"starts_at": "2026-12-03T01:00+07:00"}
    first = await case.command("/api/lessons", body, key)
    retry = await case.command("/api/lessons", body, key)
    rows = await schedule(case)

    assert first.status_code == retry.status_code == 201
    assert rows[0] == first.json() == retry.json()
    assert rows[0]["series_id"]
    assert {row["series_id"] for row in rows} == {rows[0]["series_id"]}
    assert [row["series_index"] for row in rows] == [0, 1, 2, 3]
    assert [row["starts_at"] for row in rows] == [
        f"2026-12-{day}T18:00:00Z" for day in ("02", "09", "16", "23")
    ]


@pytest.mark.br(id="BR-013")
async def test_single_move_keeps_original_position_when_it_crosses_another_date(case, weekly):
    rows = await create_series(case, weekly)
    moved = await case.update_lesson(rows[1]["id"], {"starts_at": "2026-12-20T14:00Z"})

    assert moved.status_code == 200
    assert await schedule(case) == [rows[0], rows[2], moved.json(), rows[3]]

    response = await case.update_lesson(rows[2]["id"], {"scope": "following", "duration": 45})

    assert response.status_code == 200

    updated = await schedule(case)

    assert updated[0] == rows[0] and updated[2] == moved.json()
    assert [updated[i]["ends_at"] for i in (1, 3)] == [
        "2026-12-17T10:45:00Z",
        "2026-12-24T10:45:00Z",
    ]


@pytest.mark.br(id="BR-013")
async def test_series_edit_preserves_elapsed_completed_and_cancelled_occurrences(case, weekly):
    rows = await create_series(case, weekly)

    await case.command("/api/lessons/" + rows[2]["id"] + "/complete")
    await case.command("/api/lessons/" + rows[3]["id"] + "/cancel")

    case.clock.value += timedelta(days=4)

    before = await schedule(case)
    changes = {"scope": "following", "price": 2100}
    history = await case.update_lesson(rows[0]["id"], changes)

    assert history.status_code == 409
    assert (await case.update_lesson(rows[1]["id"], changes)).status_code == 200
    assert await schedule(case) == [before[0], before[1] | {"price": 2100}, *before[2:]]


@pytest.mark.br(id="BR-013")
@pytest.mark.br(id="BR-015")
async def test_last_conflict_blocks_whole_series_until_confirmed(case, weekly):
    single = weekly | {"weekly": None, "starts_at": "2026-12-24T10:15Z"}
    existing = (await case.command("/api/lessons", single)).json()
    key = str(uuid4())
    blocked = await case.command("/api/lessons", weekly, key)

    assert blocked.status_code == 409
    assert await schedule(case) == [existing]

    conflicts = blocked.json()["conflicts"]

    assert conflicts == [
        {
            "id": existing["id"],
            "starts_at": "2026-12-24T10:15:00+00:00",
            "ends_at": "2026-12-24T11:15:00+00:00",
        }
    ]

    saved = await case.command("/api/lessons", weekly | {"confirmed_overlaps": conflicts}, key)

    assert saved.status_code == 201 and len(await schedule(case)) == 5


@pytest.mark.br(id="BR-013")
@pytest.mark.br(id="BR-015")
async def test_move_rechecks_new_conflicts_and_excludes_slots_being_replaced(case, weekly):
    rows = await create_series(case, weekly)
    single = weekly | {"weekly": None, "starts_at": "2026-12-31T10:30Z"}
    extra = (await case.command("/api/lessons", single)).json()
    changes = {"scope": "following", "starts_at": "2026-12-10T10:00Z"}
    key = str(uuid4())
    lesson_id = rows[0]["id"]
    blocked = await case.update_lesson(lesson_id, changes, key)

    assert blocked.status_code == 409
    assert await schedule(case) == [*rows, extra]

    conflicts = blocked.json()["conflicts"]

    assert [row["id"] for row in conflicts] == [extra["id"]]
    assert (
        await case.update_lesson(extra["id"], {"starts_at": "2026-12-31T10:45Z"})
    ).status_code == 200

    stale = await case.update_lesson(lesson_id, changes | {"confirmed_overlaps": conflicts}, key)

    assert stale.status_code == 409

    confirmed = changes | {"confirmed_overlaps": stale.json()["conflicts"]}
    saved = await case.update_lesson(lesson_id, confirmed, key)

    assert saved.status_code == 200
    assert (await case.update_lesson(lesson_id, confirmed, key)).json() == saved.json()
    assert [row["starts_at"] for row in (await schedule(case))[:4]] == [
        f"2026-12-{day}T10:00:00Z" for day in (10, 17, 24, 31)
    ]


@pytest.mark.br(id="BR-013")
async def test_paid_price_is_protected_on_series_change(case, weekly):
    rows = await create_series(case, weekly)
    paid = rows[2]["id"]

    assert (await case.command(f"/api/lessons/{paid}/mark-paid")).status_code == 200

    changes = {"scope": "following", "price": 1800}

    assert (await case.update_lesson(rows[1]["id"], changes)).status_code == 200
    assert [row["price"] for row in await schedule(case)] == [1500, 1800, 1500, 1800]
    assert (await case.update_lesson(paid, {"price": 0})).status_code == 409
    assert (await case.client.get("/api/finances/paid?month=2026-12")).json()["total"] == 1500


@pytest.mark.postgres
@pytest.mark.br(id="BR-013")
async def test_cancelled_transaction_rolls_back_whole_batch_and_command_key(
    case, weekly, monkeypatch
):
    rows = await create_series(case, weekly)
    key = str(uuid4())
    changes = {"scope": "following", "duration": 40}
    tutor_id = UUID((await case.client.get("/api/me/profile")).json()["id"])
    command = UpdateLesson(None, 40, None, "following")
    write = SqlLessons.update_lessons
    written = asyncio.Event()


    async def interrupt(repository, lessons):
        await write(repository, lessons)

        written.set()
        await asyncio.Future()


    with monkeypatch.context() as patch:
        patch.setattr(SqlLessons, "update_lessons", interrupt)

        async with asyncio.timeout(5), asyncio.TaskGroup() as group:
            task = group.create_task(
                case.app.state.schedule.update_lesson(
                    tutor_id, UUID(rows[0]["id"]), UUID(key), command
                )
            )

            await written.wait()
            task.cancel()

            with pytest.raises(asyncio.CancelledError):
                await task

    assert await schedule(case) == rows
    assert (await case.update_lesson(rows[0]["id"], changes, key)).status_code == 200
    assert all(row["ends_at"].endswith("T10:40:00Z") for row in await schedule(case))


@pytest.mark.br(id="BR-015")
async def test_longer_lessons_can_conflict_with_each_other_inside_one_update(case, weekly):
    rows = await create_series(case, weekly)
    move = {"starts_at": "2026-12-03T11:00Z"}

    assert (await case.update_lesson(rows[1]["id"], move)).status_code == 200

    before = await schedule(case)
    changes = {"scope": "following", "duration": 75}
    warning = await case.update_lesson(rows[0]["id"], changes)

    assert warning.status_code == 409
    assert [item["id"] for item in warning.json()["conflicts"]] == [row["id"] for row in rows[:2]]
    assert await schedule(case) == before

    changes["confirmed_overlaps"] = warning.json()["conflicts"]

    assert (await case.update_lesson(rows[0]["id"], changes)).status_code == 200
    assert [row["ends_at"] for row in (await schedule(case))[:2]] == [
        "2026-12-03T11:15:00Z",
        "2026-12-03T12:15:00Z",
    ]


@pytest.mark.br(id="BR-013")
async def test_price_change_with_unchanged_start_keeps_second_local_hour(case, weekly):
    body = weekly | {
        "starts_at": "2027-10-24T02:30:00+02:00",
        "weekly": {"until": "2027-11-07", "timezone": "Europe/Berlin"},
    }
    first, second, last = await create_series(case, body)
    later = {"starts_at": "2027-10-31T02:30:00+01:00"}

    assert second["starts_at"] == "2027-10-31T00:30:00Z"
    assert (await case.update_lesson(second["id"], later)).status_code == 200
    assert (await case.command(f"/api/lessons/{last['id']}/mark-paid")).status_code == 200

    before = await schedule(case)

    assert before[1]["starts_at"] == "2027-10-31T01:30:00Z"

    key = str(uuid4())
    changes = {"scope": "following", "starts_at": body["starts_at"], "price": 1800}
    expected = [before[0] | {"price": 1800}, before[1] | {"price": 1800}, before[2]]

    for _ in range(2):
        result = await case.update_lesson(first["id"], changes, key)

        assert result.status_code == 200
        assert await schedule(case) == expected

"""Границы серии, её история и атомарное подтверждение конфликтов."""

import asyncio
from datetime import time, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import update

from app.modules.schedule.application import UpdateLesson
from app.modules.schedule.infrastructure import SqlLessons
from app.modules.schedule.infrastructure.models import SeriesRow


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

    assert updated[0] == rows[0] | {"series_duration": 45}
    assert updated[2] == moved.json() | {"series_duration": 45}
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

    updated = await schedule(case)
    expected = [row | {"series_price": 2100} for row in before]

    assert updated[1]["version"] != before[1]["version"]
    expected[1].update(price=2100, version=updated[1]["version"])
    assert updated == expected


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
            "student_name": existing["student_name"],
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
async def test_longer_lessons_warn_about_an_individually_moved_neighbor(case, weekly):
    rows = await create_series(case, weekly)
    move = {"starts_at": "2026-12-03T11:00Z"}

    assert (await case.update_lesson(rows[1]["id"], move)).status_code == 200

    before = await schedule(case)
    changes = {"scope": "following", "duration": 75}
    warning = await case.update_lesson(rows[0]["id"], changes)

    assert warning.status_code == 409
    assert [item["id"] for item in warning.json()["conflicts"]] == [rows[1]["id"]]
    assert await schedule(case) == before

    changes["confirmed_overlaps"] = warning.json()["conflicts"]

    assert (await case.update_lesson(rows[0]["id"], changes)).status_code == 200
    assert [row["ends_at"] for row in (await schedule(case))[:2]] == [
        "2026-12-03T11:15:00Z",
        "2026-12-03T12:00:00Z",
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

        actual = await schedule(case)

        assert actual == [
            row | {"series_price": 1800, "version": actual[index]["version"]}
            for index, row in enumerate(expected)
        ]
        assert actual[2]["version"] == before[2]["version"]


@pytest.mark.br(id="BR-060")
@pytest.mark.br(id="BR-063")
async def test_open_schedule_expands_on_read_and_checks_new_conflicts(case, weekly):
    body = weekly | {"weekly": {"days": [2, 4], "timezone": "Asia/Krasnoyarsk"}}
    created = await case.command("/api/lessons", body)

    assert created.status_code == 201, created.text

    first = created.json()

    assert first["series_until"] is None and first["series_days"] == [2, 4]
    assert first["series_start_time"] == "17:00"

    window = {"start": "2027-12-06T00:00Z", "end": "2027-12-13T00:00Z"}
    far = weekly | {"weekly": None, "starts_at": "2027-12-07T10:15Z"}
    conflict = await case.command("/api/lessons", far)

    assert conflict.status_code == 409

    (slot,) = conflict.json()["conflicts"]

    assert slot["series_id"] == first["series_id"]

    later = (await case.client.get("/api/lessons", params=window)).json()

    assert [row["series_date"] for row in later] == ["2027-12-07", "2027-12-09"]
    assert slot["id"] == later[0]["id"]
    assert (await case.client.get("/api/lessons", params=window)).json() == later
    assert (
        await case.command("/api/lessons", far | {"confirmed_overlaps": [slot]})
    ).status_code == 201


@pytest.mark.br(id="BR-060")
async def test_first_actual_occurrence_and_rejected_empty_period(case, weekly):
    settings = weekly["weekly"] | {"days": [2, 5], "until": "2026-12-10"}

    for change in ({"days": []}, {"days": [1, 1]}, {"days": [8]}, {"until": "2026-12-03"}):
        response = await case.command("/api/lessons", weekly | {"weekly": settings | change})

        assert response.status_code == 422, response.text

    rows = await create_series(case, weekly | {"weekly": settings})

    assert [row["series_date"] for row in rows] == ["2026-12-04", "2026-12-08"]


@pytest.mark.br(id="BR-061")
async def test_weekdays_replacement_cancels_prepaid_and_keeps_moved_slot(case, weekly):
    days = weekly["weekly"] | {"days": [2, 4]}
    rows = await create_series(case, weekly | {"weekly": days})
    paid = rows[2]["id"]

    assert (await case.command(f"/api/lessons/{paid}/mark-paid")).status_code == 200

    moved = await case.update_lesson(rows[3]["id"], {"starts_at": "2026-12-16T13:00Z"})

    assert moved.status_code == 200

    changes = {
        "scope": "following",
        "starts_at": "2026-12-10T11:00Z",
        "weekly": days | {"days": [2, 5]},
    }
    response = await case.update_lesson(paid, changes)

    assert response.status_code == 200, response.text
    assert response.json()["series_date"] == "2026-12-11"

    after = await schedule(case)

    assert [row["series_date"] for row in after] == [
        "2026-12-03",
        "2026-12-08",
        "2026-12-10",
        "2026-12-11",
        "2026-12-15",
        "2026-12-18",
        "2026-12-22",
    ]
    assert after[2]["status"] == "cancelled" and after[2]["paid_on"] == "2026-12-01"
    assert after[4]["starts_at"] == moved.json()["starts_at"]
    assert after[4]["is_exception"] is True
    assert all(after[i]["starts_at"].endswith("T11:00:00Z") for i in [3, 5, 6])


async def preview(case, lesson, **options):
    response = await case.client.get(f"/api/lessons/{lesson}/removal", params=options)

    assert response.status_code == 200, response.text

    return response.json()


@pytest.mark.br(id="BR-061")
async def test_finish_unbounded_preserves_paid_and_history_and_stops_expansion(case, weekly):
    rows = await create_series(case, weekly | {"weekly": {"timezone": "Asia/Krasnoyarsk"}})
    first, paid, completed = [row["id"] for row in rows[1:4]]

    await case.command(f"/api/lessons/{paid}/mark-paid")
    await case.command(f"/api/lessons/{completed}/complete")

    options = {"action": "finish", "scope": "following"}
    details = await preview(case, first, **options)

    assert details["open_ended"] and details["ends_at"] is None
    assert details["paid_amount"] == 1500 and details["paid_count"] == 1
    assert details["items"][0]["paid_on"] == "2026-12-01"
    assert (
        await case.command(f"/api/lessons/{first}/remove", options | {"token": details["token"]})
    ).status_code == 200

    remaining = (await case.client.get("/api/lessons?end=2028-03-01T10:00Z")).json()

    assert [row["id"] for row in remaining] == [rows[0]["id"], paid, completed]
    assert [row["status"] for row in remaining] == ["planned", "cancelled", "completed"]
    assert remaining[1]["paid_on"] == "2026-12-01"


@pytest.mark.br(id="BR-062")
async def test_deleted_occurrence_stays_absent_when_edit_adds_a_weekday(case, weekly):
    rows = await create_series(case, weekly)
    lesson_id = rows[1]["id"]
    token = (await preview(case, lesson_id))["token"]
    path = f"/api/lessons/{lesson_id}"
    deleted = await case.command(path + "/remove", {"action": "delete", "token": token})

    assert deleted.status_code == 200
    assert (await case.client.get(path)).status_code == 404

    weekly_change = {"scope": "following", "weekly": weekly["weekly"] | {"days": [2, 4]}}

    assert (await case.update_lesson(rows[0]["id"], weekly_change)).status_code == 200

    retained = await schedule(case)

    assert [row["series_date"] for row in retained] == [
        "2026-12-03",
        "2026-12-08",
        "2026-12-15",
        "2026-12-17",
        "2026-12-22",
        "2026-12-24",
    ]


@pytest.mark.br(id="BR-062")
async def test_preview_rechecks_financial_impact_and_deletes_original_positions_only(case, weekly):
    rows = await create_series(case, weekly)

    await case.update_lesson(rows[0]["id"], {"starts_at": "2026-12-23T12:00Z"})
    await case.command(f"/api/lessons/{rows[1]['id']}/complete")

    lesson = rows[1]["id"]
    path = f"/api/lessons/{lesson}/remove"
    options = {"scope": "following", "action": "delete"}
    old = await preview(case, lesson, **options)

    assert old["count"] == 3 and old["expected_amount"] == 1500

    await case.command(f"/api/lessons/{rows[2]['id']}/mark-paid")

    key = str(uuid4())
    stale = await case.command(path, options | {"token": old["token"]}, key)

    assert stale.status_code == 409 and stale.json()["code"] == "stale_removal"
    assert len(await schedule(case)) == 4

    current = await preview(case, lesson, **options)

    assert current["paid_amount"] == 1500 and current["expected_amount"] == 1500

    for _ in range(2):
        deleted = await case.command(path, options | {"token": current["token"]}, key)

        assert deleted.json() == {"id": lesson}

    assert [row["id"] for row in await schedule(case)] == [rows[0]["id"]]
    assert (await case.client.get("/api/finances/paid?month=2026-12")).json()["total"] == 0
    assert (await case.client.get("/api/finances/outstanding")).json()["total"] == 0


@pytest.mark.br(id="BR-063")
async def test_open_schedule_warns_for_known_lesson_beyond_initial_window(case, weekly):
    far = weekly | {"weekly": None, "starts_at": "2028-12-07T10:15Z"}
    later = (await case.command("/api/lessons", far)).json()
    body = weekly | {"weekly": {"days": [4], "timezone": "Asia/Krasnoyarsk"}}
    conflict = await case.command("/api/lessons", body)

    assert conflict.status_code == 409

    (slot,) = conflict.json()["conflicts"]

    assert slot["id"] == later["id"]
    assert (
        await case.command("/api/lessons", body | {"confirmed_overlaps": [slot]})
    ).status_code == 201


@pytest.mark.postgres
@pytest.mark.br(id="BR-060")
async def test_two_windows_cannot_duplicate_new_repeats(case, weekly):
    await create_series(case, weekly | {"weekly": {"timezone": "Asia/Krasnoyarsk"}})

    params = {"start": "2027-12-01T00:00Z", "end": "2027-12-31T23:59Z"}

    async with asyncio.timeout(8):
        responses = await asyncio.gather(
            *(case.client.get("/api/lessons", params=params) for _ in range(2))
        )

    assert all(result.status_code == 200 for result in responses)
    assert responses[0].json() == responses[1].json()
    assert [row["series_date"] for row in responses[0].json()] == [
        "2027-12-02",
        "2027-12-09",
        "2027-12-16",
        "2027-12-23",
        "2027-12-30",
    ]


@pytest.mark.br(id="BR-062")
@pytest.mark.br(id="BR-042")
async def test_removing_mistaken_series_leaves_no_phantom_student_history(case, weekly):
    rows = await create_series(case, weekly)
    first = rows[0]["id"]
    path = f"/api/students/{weekly['student_id']}/preview"
    options = {"scope": "following", "action": "delete"}

    assert (await case.client.get(path)).json()["can_delete"] is False

    token = (await preview(case, first, **options))["token"]

    result = await case.command(f"/api/lessons/{first}/remove", options | {"token": token})

    assert result.status_code == 200 and await schedule(case) == []
    assert (await case.client.get(path)).json()["can_delete"] is True


@pytest.mark.br(id="BR-060")
@pytest.mark.br(id="BR-052")
async def test_open_hours_checked_past_first_window_and_legacy_gap_does_not_break_calendar(
    case, weekly, caplog
):
    body = weekly | {
        "starts_at": "2027-05-02T02:30:00+02:00",
        "weekly": {"timezone": "Europe/Berlin"},
    }
    rejected = await case.command("/api/lessons", body)

    assert rejected.status_code == 422 and rejected.json()["code"] == "nonexistent_time"

    other = await case.command(
        "/api/lessons", weekly | {"weekly": None, "starts_at": "2028-03-26T14:00Z"}
    )

    assert other.status_code == 201

    created = await case.command("/api/lessons", body | {"starts_at": "2027-05-02T03:30:00+02:00"})

    assert created.status_code == 201

    first = created.json()
    change = {"scope": "following", "starts_at": body["starts_at"]}

    assert (await case.update_lesson(first["id"], change)).status_code == 422

    async with case.engine.begin() as connection:
        await connection.execute(
            update(SeriesRow)
            .where(SeriesRow.id == UUID(first["series_id"]))
            .values(starts_at=time(2, 30))
        )

    window = {"start": "2028-03-18T00:00Z", "end": "2028-04-04T00:00Z"}
    response = await case.client.get("/api/lessons", params=window)

    assert response.status_code == 200 and [row["starts_at"] for row in response.json()] == [
        "2028-03-19T01:30:00Z",
        "2028-03-26T14:00:00Z",
        "2028-04-02T00:30:00Z",
    ]
    assert "schedule_nonexistent_local_time count=1" in caplog.text

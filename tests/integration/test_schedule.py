"""Границы календаря, доступ, повтор и параллельная запись на одно время."""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import update

from app.database.schema import AccountRow


@pytest.mark.br(id="BR-009")
@pytest.mark.br(id="BR-052")
async def test_invalid_time_or_terms_never_reserve_a_slot(case):
    await case.register()

    student_id = await case.add_student()
    body = {
        "student_id": student_id,
        "starts_at": "2026-12-01T06:00:00+07:00",
        "duration": 60,
        "price": 0,
    }
    client = case.client
    key = str(uuid4())

    for invalid in [
        {"starts_at": "2026-11-30T23:00:00"},
        {"starts_at": "-3600"},
        {"starts_at": "2027-01-06T10:00:00+00:00:30"},
        {"starts_at": "2027-01-06T10:00:00+00:00:00.1"},
        {"duration": 721},
        {"price": None},
        {"price": -1},
        {"price": False},
    ]:
        assert (await case.command("/api/lessons", body | invalid, key)).status_code == 422

    assert (
        await case.command("/api/lessons", {k: v for k, v in body.items() if k != "price"}, key)
    ).status_code == 422

    for params in [
        {"start": "-3600"},
        {"end": "1969-12-31T23:00"},
        {"start": "0001-01-01T00:00+01:00"},
        {"start": "2027-01-01T12:00+07:00", "end": "2027-01-01T05:00Z"},
    ]:
        invalid_period = await client.get("/api/lessons", params=params)

        assert invalid_period.status_code == 422
        assert invalid_period.json()["fields"]

    assert (await client.get("/api/lessons")).json() == []


@pytest.mark.br(id="BR-012")
@pytest.mark.br(id="BR-016")
async def test_calendar_boundaries_and_completion(case):
    await case.register()

    student_id = await case.add_student()
    body = {
        "student_id": student_id,
        "starts_at": "2026-12-01T06:00:00+07:00",
        "duration": 60,
        "price": 0,
    }
    client = case.client
    key = str(uuid4())
    case.clock.value -= timedelta(seconds=1)
    result = await case.command("/api/lessons", body, key)

    assert result.status_code == 201, result.text

    lesson = result.json()

    assert lesson["starts_at"] == "2026-11-30T23:00:00Z"
    assert lesson["status"] == "planned" and not lesson["requires_mark"]

    path = f"/api/lessons/{lesson['id']}"
    case.clock.value += timedelta(seconds=1)

    assert (await client.get(path)).json()["requires_mark"]
    assert (await client.get("/api/lessons", params={"start": "2026-12-01T00:00:00Z"})).json() == []
    assert (await client.get("/api/lessons", params={"student_id": student_id})).json()[0][
        "id"
    ] == lesson["id"]

    done = await case.command(path + "/complete")

    assert done.json()["status"] == "completed" and not done.json()["requires_mark"]
    assert (await case.command("/api/lessons", body, key)).json() == done.json()
    assert (await client.get(path)).json() == done.json()


@pytest.mark.br(id="BR-012")
async def test_other_tutor_cannot_access_another_schedule(case):
    await case.register()

    client = case.client
    body = {
        "student_id": await case.add_student(),
        "starts_at": "2026-12-01T06:00:00+07:00",
        "duration": 60,
        "price": 0,
    }
    lesson = await case.command("/api/lessons", body)
    path = "/api/lessons/" + lesson.json()["id"]

    client.cookies.clear()

    case.email = f"other-{uuid4().hex}@example.com"

    await case.register()
    assert (await client.get(path)).status_code == 404
    assert (await case.command(path + "/complete")).status_code == 404
    assert (await case.command(path + "/cancel")).status_code == 404
    assert (await case.update_lesson(lesson.json()["id"], {"price": 50})).status_code == 404
    assert (await case.command("/api/lessons", body)).status_code == 404
    assert (await client.get("/api/lessons")).json() == []


@pytest.mark.br(id="BR-015")
async def test_only_confirm_known_overlaps(case):
    await case.register()

    body = {
        "student_id": await case.add_student(),
        "starts_at": "2026-12-03T17:00Z",
        "duration": 60,
        "price": 1500,
    }
    first = await case.command("/api/lessons", body)

    assert first.status_code == 201

    second = body | {"starts_at": "2026-12-03T17:30Z"}
    warning = await case.command("/api/lessons", second)

    assert warning.status_code == 409 and warning.json()["code"] == "lesson_overlap"
    assert (
        await case.command("/api/lessons", body | {"starts_at": "2026-12-03T18:00Z"})
    ).status_code == 201

    revised = await case.command(
        "/api/lessons", second | {"confirmed_overlaps": warning.json()["conflicts"]}
    )

    assert revised.status_code == 409 and len(revised.json()["conflicts"]) == 2

    saved = await case.command(
        "/api/lessons", second | {"confirmed_overlaps": revised.json()["conflicts"]}
    )

    assert saved.status_code == 201
    assert len((await case.client.get("/api/lessons")).json()) == 3


@pytest.mark.postgres
@pytest.mark.br(id="BR-015")
async def test_parallel_planning_warns_the_second_writer(case):
    await case.register()

    body = {
        "student_id": await case.add_student(),
        "starts_at": "2026-12-03T17:00Z",
        "duration": 60,
        "price": 1500,
    }
    results = await asyncio.wait_for(
        asyncio.gather(*(case.command("/api/lessons", body) for _ in range(2))), timeout=5
    )

    assert sorted(result.status_code for result in results) == [201, 409]
    assert len((await case.client.get("/api/lessons")).json()) == 1


@pytest.mark.br(id="BR-012")
async def test_student_cannot_write_even_with_an_existing_session(case):
    await case.register()

    body = {
        "student_id": await case.add_student(),
        "starts_at": "2026-12-03T17:00Z",
        "duration": 60,
        "price": 0,
    }
    lesson = (await case.command("/api/lessons", body)).json()

    async with case.engine.begin() as connection:
        await connection.execute(
            update(AccountRow).where(AccountRow.email == case.email).values(role="student")
        )

    for response in (
        await case.command("/api/lessons", body),
        await case.update_lesson(lesson["id"], {"price": 90}),
        await case.command(f"/api/lessons/{lesson['id']}/cancel"),
        await case.command(f"/api/lessons/{lesson['id']}/complete"),
    ):
        assert response.status_code == 403
        assert response.json()["code"] == "tutor_required"


@pytest.mark.br(id="BR-012")
@pytest.mark.br(id="BR-015")
async def test_extension_warns_until_paid_neighbor_is_cancelled(case):
    await case.register()

    body = {
        "student_id": await case.add_student(),
        "starts_at": "2026-12-03T17:00Z",
        "duration": 60,
        "price": 900,
    }
    first = (await case.command("/api/lessons", body)).json()
    neighbor = (
        await case.command("/api/lessons", body | {"starts_at": "2026-12-03T18:00Z"})
    ).json()
    path = "/api/lessons/" + neighbor["id"]

    assert (await case.command(path + "/mark-paid")).status_code == 200

    key = str(uuid4())
    warning = await case.update_lesson(first["id"], {"duration": 90}, key)

    assert warning.status_code == 409
    assert [row["id"] for row in warning.json()["conflicts"]] == [neighbor["id"]]
    assert (await case.client.get("/api/lessons/" + first["id"])).json() == first

    cancelled = await case.command(path + "/cancel")

    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["paid_on"] == "2026-12-01"
    assert (await case.command(path + "/complete")).status_code == 409

    extended = await case.update_lesson(first["id"], {"duration": 90}, key)

    assert extended.status_code == 200 and extended.json()["ends_at"] == "2026-12-03T18:30:00Z"
    assert (await case.client.get(path)).json() == cancelled.json()


@pytest.mark.br(id="BR-012")
async def test_patch_does_not_replace_student_or_clear_omitted_fields(case):
    await case.register()

    body = {
        "student_id": await case.add_student(),
        "starts_at": "2026-12-03T17:00Z",
        "duration": 60,
        "price": 950,
    }
    saved = (await case.command("/api/lessons", body)).json()
    key = str(uuid4())

    for change in (
        {"student_id": str(uuid4())},
        {"scope": "following", "price": 950},
    ):
        assert (await case.update_lesson(saved["id"], change, key)).status_code == 422

    changed = await case.update_lesson(saved["id"], {"price": 1000}, key)

    assert changed.json()["version"] != saved["version"]
    assert changed.json() == saved | {"price": 1000, "version": changed.json()["version"]}
    assert (await case.update_lesson(saved["id"], {"price": 10}, key)).status_code == 409


async def test_replay_preserves_the_original_offset_and_creates_only_one_lesson(case):
    await case.register()

    key = str(uuid4())
    body = {
        "student_id": await case.add_student(),
        "starts_at": "2027-01-04T10:00:00Z",
        "duration": 60,
        "price": 1500,
    }
    first = await case.command("/api/lessons", body, key)
    retry = await case.command("/api/lessons", body, key)
    changed = await case.command(
        "/api/lessons", body | {"starts_at": "2027-01-04T17:00:00+07:00"}, key
    )

    assert first.status_code == retry.status_code == 201
    assert retry.json() == first.json()
    assert changed.status_code == 409
    assert (await case.client.get("/api/lessons")).json() == [first.json()]


@pytest.mark.br(id="BR-057")
async def test_correcting_completed_lesson_keeps_payment_until_it_becomes_free(case):
    await case.register()

    body = {
        "student_id": await case.add_student(),
        "starts_at": "2026-11-29T17:00Z",
        "duration": 60,
        "price": 1500,
    }
    lesson = (await case.command("/api/lessons", body)).json()["id"]
    path = f"/api/lessons/{lesson}"

    await case.command(path + "/complete")

    payment = (await case.command(path + "/mark-paid")).json()
    changed = (
        await case.update_lesson(lesson, {"starts_at": "2026-11-30T12:00Z", "price": 1800})
    ).json()

    assert changed["status"] == "completed" and not changed["requires_mark"]
    assert changed["paid_on"] == "2026-12-01" and changed["payment_version"] == payment["version"]
    assert (await case.client.get("/api/finances/paid?month=2026-12")).json()["total"] == 1800

    restore = {"status": "completed", "version": changed["version"]}
    restored = await case.command(path + "/restore", restore)

    assert restored.json()["requires_mark"] and restored.json()["paid_on"] == "2026-12-01"

    free = (await case.update_lesson(lesson, {"price": 0})).json()

    assert free["paid_on"] is None and free["payment_version"] is None
    assert (await case.update_lesson(lesson, {"price": 1300})).json()["paid_on"] is None
    assert (await case.client.get("/api/finances/paid?month=2026-12")).json()["total"] == 0


@pytest.mark.br(id="BR-057")
@pytest.mark.br(id="BR-015")
async def test_restore_safeguards_specific_cancellation_and_checks_new_overlap(case):
    await case.register()

    body = {
        "student_id": await case.add_student(),
        "starts_at": "2026-12-03T17:00Z",
        "duration": 60,
        "price": 1500,
    }
    lesson = (await case.command("/api/lessons", body)).json()["id"]
    path = f"/api/lessons/{lesson}"
    key = str(uuid4())
    cancelled = (await case.command(path + "/cancel", key=key)).json()
    restore = {"status": "cancelled", "version": cancelled["version"]}

    assert (await case.command(path + "/restore", restore)).json()["status"] == "planned"

    newer = (await case.command(path + "/cancel")).json()

    assert (await case.command(path + "/cancel", key=key)).status_code == 409
    assert (await case.command(path + "/restore", restore)).status_code == 409
    assert (await case.command("/api/lessons", body)).status_code == 201

    restore["version"] = newer["version"]
    blocked = await case.command(path + "/restore", restore)

    assert blocked.status_code == 409 and blocked.json()["code"] == "lesson_overlap"
    assert (await case.client.get(path)).json() == newer

    accepted = await case.command(
        path + "/restore", restore | {"confirmed_overlaps": blocked.json()["conflicts"]}
    )

    assert accepted.json()["status"] == "planned"

"""Жизненный цикл доступных событий и напоминаний на часах сервера."""

from datetime import timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image

from tests.integration.student_steps import plan, transition
from tests.integration.test_connections import accept, change, issue, participant, register_student
from tests.integration.test_materials import link, remove, send


async def inbox(case, unread=False):
    response = await case.client.get("/api/notifications", params={"unread": unread})

    assert response.status_code == 200, response.text

    return response.json()


@pytest.mark.br(id="BR-034")
async def test_batch_is_one_notice_and_revoked_messages_do_not_leak(case):
    await case.register()

    card = await case.add_student()
    invite = await issue(case, card)

    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        await accept(pupil, invite)

        items = [await link(case) for _ in range(5)]

        assert await inbox(pupil) == {"items": [], "unread": 0}

        batch = (await send(case, card, invite["id"], items)).json()["id"]
        feed = await inbox(pupil)

        assert feed == await inbox(pupil, True)

        [notice] = feed["items"]

        assert notice["count"] == 5 and notice["id"] == batch and feed["unread"] == 1

        path = f"/api/notifications/{batch}/read"

        assert (await case.client.post(path)).status_code == 404
        assert (await pupil.client.post(path)).status_code == 204
        assert (await pupil.client.post(path)).status_code == 204
        assert (await inbox(pupil, True)) == {"items": [], "unread": 0}
        assert (await inbox(pupil))["items"][0]["read"]

        for row in (await case.client.get("/api/materials")).json():
            await remove(case, row["id"], [row["uses"][0]["id"]])

        assert (await inbox(pupil))["items"] == []
        assert (await pupil.client.post(path)).status_code == 404


@pytest.mark.br(id="BR-034")
async def test_series_is_one_message_and_moves_keep_their_own_time(case):
    await case.register()

    card = await case.add_student()
    invite = await issue(case, card)

    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        await accept(pupil, invite)

        lesson = await plan(
            case, card, "2026-12-03T10:00Z", weekly={"until": "2026-12-24", "timezone": "UTC"}
        )
        [notice] = (await inbox(pupil))["items"]

        assert notice["kind"] == "series" and len(notice["days"]) == 1

        for hour in (11, 12):
            result = await case.update_lesson(lesson, {"starts_at": f"2026-12-03T{hour}:00Z"})

            assert result.status_code == 200, result.text

        feed = await inbox(pupil)

        assert feed["unread"] == 3
        assert len({n["original_start"] for n in feed["items"]}) == 3
        assert {n["starts_at"] for n in feed["items"]} == {"2026-12-03T12:00:00Z"}
        assert (await pupil.client.post("/api/notifications/read")).status_code == 204
        assert (await inbox(pupil))["unread"] == 0
        assert (await change(case, card, "disconnect", invite["id"])).status_code == 200
        assert (await inbox(pupil))["items"] == []


@pytest.mark.br(id="BR-035")
async def test_only_future_reminders_with_personal_settings_and_no_replay(case):
    await case.register()

    card = await case.add_student()
    invite = await issue(case, card)
    tick = case.app.state.notifications.deliver_due

    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        await accept(pupil, invite)

        lesson = await plan(case, card, "2026-12-02T02:00Z")
        path = "/api/me/reminders"
        defaults = (await pupil.client.get(path)).json()

        assert defaults == {"day": True, "hour": True, "assignment_day": True}
        assert (await pupil.client.put(path, json=defaults | {"day": False})).status_code == 204
        await tick()
        assert (await inbox(case))["items"] == []

        case.clock.value += timedelta(hours=2)

        await tick()
        await tick()

        [notice] = (await inbox(case))["items"]

        assert notice["kind"] == "day"
        assert len((await inbox(pupil))["items"]) == 1
        await pupil.client.put(path, json=defaults)
        await tick()
        assert len((await inbox(pupil))["items"]) == 1
        assert (
            await case.update_lesson(lesson, {"starts_at": "2026-12-02T04:00Z"})
        ).status_code == 200
        assert (await inbox(case))["unread"] == 0

        case.clock.value += timedelta(hours=23)

        await tick()
        assert [x["kind"] for x in (await inbox(case, True))["items"]] == ["day"]

        case.clock.value += timedelta(hours=2)

        await tick()
        await tick()
        assert [x["kind"] for x in (await inbox(case, True))["items"]] == ["hour"]
        assert len([n for n in (await inbox(pupil))["items"] if n["kind"] == "hour"]) == 1
        assert (await transition(case, card, "archive")).status_code == 200
        assert (await inbox(case))["unread"] == 0
        assert (await inbox(pupil))["unread"] == 0

        case.clock.value += timedelta(minutes=5)

        assert (await transition(case, card, "restore", schedule=True)).status_code == 200
        await tick()
        assert (await inbox(case))["unread"] == 0
        assert not any(n["kind"] in {"day", "hour"} for n in (await inbox(pupil, True))["items"])


@pytest.mark.br(id="BR-035")
async def test_daily_stays_unread_when_hourly_is_disabled(case):
    await case.register()

    card = await case.add_student()
    tick = case.app.state.notifications.deliver_due
    prefs = {"day": True, "hour": False, "assignment_day": False}

    await plan(case, card, "2026-12-02T02:00Z")
    assert (await case.client.put("/api/me/reminders", json=prefs)).status_code == 204

    case.clock.value += timedelta(hours=2)

    await tick()

    case.clock.value += timedelta(hours=23)

    await tick()
    assert [r["kind"] for r in (await inbox(case, True))["items"]] == ["day"]

    case.clock.value += timedelta(hours=1)

    assert (await inbox(case))["unread"] == 0


@pytest.mark.br(id="BR-028")
@pytest.mark.br(id="BR-034")
@pytest.mark.br(id="BR-041")
async def test_failed_fifth_upload_does_not_publish_partial_lesson_batch(case):
    await case.register()

    card = await case.add_student()
    invite = await issue(case, card)
    lesson = await plan(case, card, "2026-12-01T10:00Z")
    image = BytesIO()

    Image.new("RGB", (4, 4)).save(image, "JPEG")

    async with participant(case) as pupil:
        await register_student(pupil, invite["token"])
        await accept(pupil, invite)

        items = []

        for pos in range(5):
            result = await case.client.post(
                "/api/materials/uploads",
                headers={"X-Filename": "scan.jpg", "Idempotency-Key": str(uuid4())},
                content=image.getvalue() if pos < 4 else b"not a photo",
            )

            if pos < 4:
                assert result.status_code == 201

                items.append(result.json()["id"])
            else:
                assert result.status_code == 422

        assert (await pupil.client.get("/api/student/materials")).json() == []
        assert (await inbox(pupil))["items"] == []
        assert (await send(case, card, invite["id"], items, lesson)).status_code == 200

        [event] = (await inbox(pupil))["items"]
        files = await pupil.client.get("/api/student/materials", params={"lesson_id": lesson})

        assert event["count"] == 4 and event["lesson_id"] == lesson
        assert {file["id"] for file in files.json()} == set(items)
        assert (await case.client.get("/api/materials?scope=library")).json() == []
